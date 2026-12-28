"""C2 regression through production artifact/scorer with frozen real query embeddings, no API."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import benchmark_slotbot_rag as b
from benchmark_slotbot_rag_guarded import extend_cache
from slotbot_rag_holdout import cases

from slotagent.chatbot import guide
from slotagent.chatbot import guide_embeddings as e
from slotagent.chatbot import guide_hybrid as h


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-cache", type=Path, required=True)
    parser.add_argument("--holdout-cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--export-public-cache", action="store_true", help="Regenerate artifact from matching existing public vectors; no network")
    args = parser.parse_args()
    old = json.loads((b.HERE / "data/slotbot_rag_benchmark_100.json").read_text(encoding="utf8")) + b.validation_cases()
    fresh = cases()
    # No key is read; if a matching fingerprint is absent the helpers fail closed.
    base = b.authorized_semantic(old, Path("unused"), args.base_cache, allow_network=False,
                                 allow_legacy_brand=not args.export_public_cache)
    if args.export_public_cache:
        obj = dict(signature=e.document_signature(guide.get_guide_index().sections), model=e.MODEL,
                   dimensions=e.DIMENSIONS, vectors=base.matrix.tolist())
        e.CACHE_FILE.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf8")
    extended = extend_cache(base, fresh, Path("unused"), args.holdout_cache, allow_network=False)
    args.out.mkdir(parents=True, exist_ok=True)
    runtime = e.RuntimeScorer(embed=extended.query_vector)
    with patch.object(h, "runtime_scorer", lambda: runtime):
        b.run(old, "C2-regression", "C2", True, None, args.out)
        b.run(fresh, "C2-holdout", "C2", True, None, args.out)


if __name__ == "__main__":
    main()
