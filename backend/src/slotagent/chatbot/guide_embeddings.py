"""Opt-in runtime embeddings: public document artifact, bounded memory cache, safe fallback."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

import numpy as np
from openai import OpenAI

from slotagent.chatbot import guide
from slotagent.chatbot.guide_security import sensitive_text

MODEL = "text-embedding-3-small"
DIMENSIONS = 512
CACHE_FILE = Path(__file__).with_name("guide_document_vectors.json")
CACHE_LIMIT = 256
CACHE_TTL = 300
COOLDOWN = 30
log = logging.getLogger(__name__)


def document_signature(sections, *, legacy_brand=False):
    texts = [s.heading + "\n" + s.text for s in sections]
    if legacy_brand:
        # The existing vectors were built before the display-only SlotBot rebrand.
        texts = [text.replace("SlotBot", "ChatBot") for text in texts]
    data = [MODEL, DIMENSIONS, texts]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode("utf-8")).hexdigest()


def load_documents(path, sections):
    obj = json.loads(path.read_text(encoding="utf-8"))
    if obj.get("model") != MODEL or obj.get("dimensions") != DIMENSIONS:
        raise ValueError("stale document embedding artifact")
    matrix = np.asarray(obj["vectors"], dtype=float)
    if matrix.ndim != 2 or matrix.shape[1] != DIMENSIONS or not 0 < len(matrix) <= len(sections):
        raise ValueError("invalid document embedding artifact")
    # Appending public FAQs does not invalidate embeddings of the unchanged prefix.
    # Verify the exact original signature; new sections remain lexical-only until rebuilt.
    prefix = sections[:len(matrix)]
    valid_signatures = {document_signature(prefix), document_signature(prefix, legacy_brand=True)}
    if obj.get("signature") not in valid_signatures:
        raise ValueError("stale document embedding artifact")
    if not np.isfinite(matrix).all() or np.any(np.linalg.norm(matrix, axis=1) == 0):
        raise ValueError("invalid document embedding artifact")
    return np.pad(matrix, ((0, len(sections) - len(matrix)), (0, 0)))


def embed_query(text):
    # Never use a custom base URL or pass a credential embedded in a question.
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or sensitive_text(text):
        raise ValueError("embedding unavailable")
    with OpenAI(api_key=key, base_url="https://api.openai.com/v1", timeout=3.0, max_retries=0) as client:
        reply = client.embeddings.create(model=MODEL, dimensions=DIMENSIONS, input=[text])
    if len(reply.data) != 1 or reply.data[0].index != 0:
        raise ValueError("invalid query embedding response")
    return reply.data[0].embedding


class RuntimeScorer:
    threshold = 0.35

    def __init__(self, path=CACHE_FILE, embed=embed_query, clock=time.monotonic):
        self.path, self.embed, self.clock = path, embed, clock
        self.lock = threading.Lock()
        self.cache = OrderedDict()
        self.documents = None
        self.retry_at = 0.0

    def scores(self, question):
        if not isinstance(question, str) or not question.strip() or len(question) > guide.MAX_QUERY_CHARS or sensitive_text(question):
            raise ValueError("invalid embedding input")
        # Only hashes and vectors, never raw questions; process-local bounded TTL.
        key = hashlib.sha256(question.encode("utf-8")).digest()
        if not self.lock.acquire(blocking=False):
            raise ValueError("embedding busy; use BM25")
        try:
            now = self.clock()
            if self.documents is None:
                if now < self.retry_at:
                    raise ValueError("embedding unavailable")
                try:
                    matrix = load_documents(self.path, guide.get_guide_index().sections)
                    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                    # Zero rows represent new, unembedded FAQs, not semantic matches.
                    self.documents = np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms != 0)
                    log.info("guide embedding artifact ready; sections=%d", len(matrix))
                except Exception:
                    self.retry_at = now + COOLDOWN
                    log.warning("guide embedding artifact unavailable; using BM25")
                    raise ValueError("embedding unavailable") from None
            for expired in [k for k, (created, _) in self.cache.items() if now - created >= CACHE_TTL]:
                self.cache.pop(expired, None)
            cached = self.cache.get(key)
            if cached is not None and now - cached[0] < CACHE_TTL:
                self.cache.move_to_end(key)
                vector = cached[1]
                log.debug("guide query embedding cache hit")
            else:
                self.cache.pop(key, None)
                if now < self.retry_at:
                    raise ValueError("embedding unavailable")
                try:
                    vector = np.asarray(self.embed(question), dtype=float)
                    if vector.shape != (DIMENSIONS,) or not np.isfinite(vector).all() or not np.linalg.norm(vector):
                        raise ValueError("invalid query vector")
                    vector = vector / np.linalg.norm(vector)
                except Exception:
                    self.retry_at = self.clock() + COOLDOWN
                    log.warning("guide query embedding unavailable; using BM25")
                    raise ValueError("embedding unavailable") from None
                if not self.cache:
                    log.info("guide query embedding available")
                self.cache[key] = (self.clock(), vector)
                while len(self.cache) > CACHE_LIMIT:
                    self.cache.popitem(last=False)
            return self.documents @ vector
        finally:
            self.lock.release()


@lru_cache(maxsize=1)
def runtime_scorer():
    return RuntimeScorer()
