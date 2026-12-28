"""Guarded hybrid validation: reuse frozen base embeddings, optionally add new ones.

By default no API request is made. --semantic-env authorizes only fresh synthetic
question embeddings, and --live explicitly enables <=20 real guide generations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import benchmark_slotbot_rag as b
import pytest
from slotbot_rag_holdout import cases as holdout_cases

from slotagent.chatbot import guide, guide_hybrid
from slotagent.chatbot.guide_answer import GuideAnswerer
from slotagent.common.llm import ModelError, ProviderModel


def extend_cache(base, fresh, envfile, out, *, allow_network=True):
    from dotenv import dotenv_values
    from openai import OpenAI

    questions = list(dict.fromkeys(c["question"] for c in fresh))
    prefixes = (
        "Runner: ",
        "파일 명세: ",
        "외부 API: ",
        "파일 명세, Runner, 외부 API: ",
        "Runner 연결 순서: ",
        "Runner doctor 점검: ",
        guide.TOPIC + ": ",
    )
    queries = list(
        dict.fromkeys(questions + [p + c["question"] for c in fresh if c.get("turn") == 2 for p in prefixes])
    )
    missing = []
    for q in queries:
        try:
            base.query_vector(q)
        except KeyError:
            missing.append(q)
    model, dimensions = "text-embedding-3-small", 512
    signature = hashlib.sha256(json.dumps([model, dimensions, missing], ensure_ascii=False).encode()).hexdigest()
    cache = out / f"holdout-vectors-{signature[:16]}.json"
    if cache.is_file():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("signature") != signature or len(saved["vectors"]) != len(missing):
            raise RuntimeError("Holdout cache mismatch")
        vectors = saved["vectors"]
        print(f"Reused {len(vectors)} new-question vectors", flush=True)
    else:
        if not allow_network:
            raise RuntimeError("Matching holdout query cache required; network disabled")
        key = dotenv_values(envfile).get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY not configured")
        client = OpenAI(api_key=key, base_url="https://api.openai.com/v1", timeout=25, max_retries=0)
        vectors, tokens = [], 0
        try:
            for start in range(0, len(missing), 64):
                reply = client.embeddings.create(model=model, dimensions=dimensions, input=missing[start : start + 64])
                vectors.extend(x.embedding for x in sorted(reply.data, key=lambda x: x.index))
                tokens += reply.usage.total_tokens
        except Exception as exc:
            raise RuntimeError(f"New-query embedding request failed: {type(exc).__name__}") from None
        if len(vectors) != len(missing):
            raise RuntimeError("Unexpected holdout embedding count")
        cache.write_text(json.dumps({"signature": signature, "vectors": vectors, "tokens": tokens}), encoding="utf-8")
        print(
            f"New synthetic query embeddings: {len(vectors)} vectors, {tokens} tokens; no manual re-embedding",
            flush=True,
        )
    mapping = dict(zip(missing, vectors, strict=True))

    def query_vector(q):
        return mapping[q] if q in mapping else base.query_vector(q)

    return guide_hybrid.SemanticVectorScorer(base.matrix, query_vector)


# 20 fixed cases: ordinary guidance, prior regression, new guidance, and negative.
LIVE_IDS = (21, 22, 23, 33, 34, 42, 52, 61, 71, 72, 80, 205, 206, 213, 214, 97, 98, 133, 136, 140)


def live_quality(all_cases, results, scorer, envfile, out):
    from dotenv import dotenv_values

    key = dotenv_values(envfile).get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    destination = out / "live-quality.json"
    records = json.loads(destination.read_text(encoding="utf-8")) if destination.is_file() else []
    if any(r["id"] not in LIVE_IDS for r in records) or len(records) > len(LIVE_IDS):
        raise RuntimeError("Unexpected previous generation records")
    completed = {r["id"] for r in records}
    by_id = {c["id"]: c for c in all_cases}
    route_by_id = {c["id"]: c for c in results}
    usage = []

    class TracedProvider(ProviderModel):
        def chat(self, **request):
            assert request["max_api_retries"] == 0 and request["tools"] == []
            assert set(json.loads(request["messages"][-1]["content"])) == {"question", "documents"}
            if len(usage) >= len(LIVE_IDS):
                raise RuntimeError("Live generation limit reached")
            record = {}
            usage.append(record)
            try:
                reply = super().chat(**request)
            except ModelError as exc:
                record["error"] = exc.reason
                raise
            record.update(
                input_tokens=reply.in_tokens, output_tokens=reply.out_tokens, finish_reason=reply.finish_reason
            )
            return reply

    with pytest.MonkeyPatch.context() as m:
        m.setenv("OPENAI_API_KEY", key)
        m.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        m.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C1")
        m.setattr(guide_hybrid, "semantic_scorer", lambda: scorer)
        answerer = GuideAnswerer(TracedProvider(), "openai", "gpt-5.4-mini")
        for cid in LIVE_IDS:
            if cid in completed:
                continue
            c = by_id[cid]
            route = route_by_id[cid]["route"]
            data = guide.retrieve({"text": c["question"]}) if route == "guide" else {"found": False, "citations": []}
            start = len(usage)
            result = answerer.generate(c["question"], data)
            cited = [x["heading"] for x in result.get("answer_citations", [])]
            status = result.get("generation_status", "not_called")
            record = {
                "id": cid,
                "question": c["question"],
                "expected": c["expected"],
                "route": route,
                "retrieved": [x["heading"] for x in data.get("citations", [])],
                "status": status,
                "answer": result.get("answer"),
                "answer_citations": result.get("answer_citations", []),
                "usage": usage[start:] if len(usage) > start else [],
                "evidence_check": bool(cited and set(cited) & set(c["expected"]))
                if c["expected"]
                else not data.get("found"),
            }
            records.append(record)
            destination.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            print(cid, status, record["evidence_check"], flush=True)
            if any(x.get("error") for x in record["usage"]):
                print("Provider failure; stopping without retry. Completed records retained.", flush=True)
                break
    print(
        f"Recorded {len(records)}/{len(LIVE_IDS)} quality cases; "
        f"actual GPT attempts {sum(len(r['usage']) for r in records)} total. "
        "Evidence/status checked; answer correctness requires review.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--semantic-env", type=Path, help="Authorize additional public/synthetic embeddings")
    parser.add_argument("--live", action="store_true", help="Explicitly authorize up to 20 GPT-5.4-mini guide calls")
    args = parser.parse_args()
    if args.live and not args.semantic_env:
        parser.error("--live requires --semantic-env")
    args.out.mkdir(parents=True, exist_ok=True)
    old = (
        json.loads((b.HERE / "data/slotbot_rag_benchmark_100.json").read_text(encoding="utf-8")) + b.validation_cases()
    )
    fresh = holdout_cases()
    (args.out / "holdout_cases.json").write_text(json.dumps(fresh, ensure_ascii=False, indent=2), encoding="utf-8")
    # No network permitted when the base cache is missing.
    base = b.authorized_semantic(old, Path("unused"), args.base_cache, allow_network=False)
    baseline = b.run(old, "C1-regression", "C1", True, base, args.out)
    b.run(fresh, "A-holdout", "A", False, None, args.out)
    b.run(fresh, "C0-holdout", "C0", True, None, args.out)
    if not args.semantic_env:
        print("New semantic embeddings and actual GPT NOT RUN; use authorized flags on network-enabled PC.", flush=True)
        return
    probe = {"id": 0, "category": "preflight", "question": "Runner란 무엇인가요?", "expected": [b.HEADS[10]]}
    if not b.run([probe], "preflight", "A", False, None, args.out)[0]["pass"]:
        raise RuntimeError("Local API preflight failed")
    extended = extend_cache(base, fresh, args.semantic_env, args.out)
    held = b.run(fresh, "C1-holdout", "C1", True, extended, args.out)
    if args.live:
        live_quality(old + fresh, baseline + held, extended, args.semantic_env, args.out)


if __name__ == "__main__":
    main()
