"""
audit_presidio_collisions.py — quantify default-recognizer collisions

Loads Presidio's predefined recognizers (no stripping) and measures how
often each one fires at score >= 0.5 against random Indian-shape numerics.
This identifies which Presidio recognizers should be stripped or which
scoring adjustments are needed before adding a new bare-numeric Indian
recognizer.

When to run:
  - After bumping presidio-analyzer or its model files.
  - Before adding any new bare-numeric Indian recognizer (audit which
    Presidio defaults already claim that shape).
  - As CI sanity check after editing
    `PIIClassifier._strip_presidio_*_recognizers`.

Usage:
  python -m scripts.audit_presidio_collisions
  python -m scripts.audit_presidio_collisions --shape 9digit --samples 100
  python -m scripts.audit_presidio_collisions --filter AU_

Output: a markdown table to stdout (paste into PR descriptions / commit
messages). Deterministic with a fixed RNG seed so repeated runs match.

History — collision rates that drove past stripping decisions:
  - 2026-05-04: AU_ACN 14%, AU_TFN 12% on 9-digit;  AU_MEDICARE 6% on
    10-digit-starting-2-6.  All three stripped.  AU_ABN 0% — kept.
"""
from __future__ import annotations

import argparse
import random
import sys
from typing import Callable

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider


# ---------------------------------------------------------------------------
# Shape generators. Each returns a string sampled from the named numeric
# shape using the provided Random instance (so the script is deterministic).
# ---------------------------------------------------------------------------
ShapeGen = Callable[[random.Random], str]

SHAPES: dict[str, tuple[str, ShapeGen]] = {
    "8digit": (
        "8-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(8)),
    ),
    "9digit": (
        "9-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(9)),
    ),
    "10digit": (
        "10-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(10)),
    ),
    "10digit_2_6": (
        "10-digit starting [2-6]",
        lambda r: str(r.randint(2, 6)) + "".join(str(r.randint(0, 9)) for _ in range(9)),
    ),
    "10digit_6_9": (
        "10-digit starting [6-9] (Indian phone shape)",
        lambda r: str(r.randint(6, 9)) + "".join(str(r.randint(0, 9)) for _ in range(9)),
    ),
    "11digit": (
        "11-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(11)),
    ),
    "12digit": (
        "12-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(12)),
    ),
    "14digit": (
        "14-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(14)),
    ),
    "16digit": (
        "16-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(16)),
    ),
    "17digit": (
        "17-digit pure numeric",
        lambda r: "".join(str(r.randint(0, 9)) for _ in range(17)),
    ),
}


def build_unstripped_analyzer() -> AnalyzerEngine:
    """Build an analyzer with Presidio's predefined recognizers ONLY — no
    stripping, no Indian recognizers. We want to see exactly what Presidio
    fires on out of the box."""
    config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
    }
    nlp = NlpEngineProvider(nlp_configuration=config).create_engine()
    registry = RecognizerRegistry()
    registry.load_predefined_recognizers(nlp_engine=nlp)
    return AnalyzerEngine(registry=registry, nlp_engine=nlp)


def audit_shape(
    analyzer: AnalyzerEngine,
    generator: ShapeGen,
    samples: int,
    filter_prefix: str | None,
    seed: int,
) -> dict[str, list[str]]:
    """Generate `samples` strings and return a map of entity_type → matched
    sample strings (each entity firing at score >= 0.5)."""
    rng = random.Random(seed)
    hits: dict[str, list[str]] = {}
    for _ in range(samples):
        s = generator(rng)
        for r in analyzer.analyze(text=s, language="en", score_threshold=0.5):
            if filter_prefix and not r.entity_type.startswith(filter_prefix):
                continue
            hits.setdefault(r.entity_type, []).append(s)
    return hits


def render_table(
    rows: list[tuple[str, str, int, int, list[str]]],
    samples: int,
) -> None:
    """rows = (shape_label, entity_type, hit_count, total_samples, examples)."""
    print("| Shape | Entity | Hit rate | Examples |")
    print("|---|---|---|---|")
    for shape_label, entity, hits, total, examples in rows:
        if entity == "(none)":
            print(f"| {shape_label} | (none) | 0% (0/{total}) | — |")
        else:
            pct = hits * 100 // total
            ex = ", ".join(f"`{s}`" for s in examples[:3])
            print(f"| {shape_label} | {entity} | {pct}% ({hits}/{total}) | {ex} |")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Audit Presidio default recognizers for collision rates against "
            "Indian-shape numerics. Output is a markdown table."
        ),
    )
    parser.add_argument(
        "--shape",
        choices=list(SHAPES.keys()) + ["all"],
        default="all",
        help="Numeric shape to audit (default: all shapes).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=50,
        help="Samples per shape (default: 50).",
    )
    parser.add_argument(
        "--filter",
        default=None,
        help=(
            "Only show entities starting with this prefix (e.g., 'AU_', "
            "'US_'). Default: show all."
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="RNG seed (default: 42 — keep stable for reproducible audits).",
    )
    args = parser.parse_args()

    print(
        f"# Presidio collision audit — {args.samples} samples per shape, "
        f"seed={args.seed}, filter={args.filter or '(all entities)'}\n"
    )

    analyzer = build_unstripped_analyzer()
    shapes_to_run = (
        SHAPES if args.shape == "all" else {args.shape: SHAPES[args.shape]}
    )

    rows: list[tuple[str, str, int, int, list[str]]] = []
    for shape_key, (label, gen) in shapes_to_run.items():
        hits = audit_shape(analyzer, gen, args.samples, args.filter, args.seed)
        if not hits:
            rows.append((label, "(none)", 0, args.samples, []))
            continue
        for entity, samples_hit in sorted(hits.items()):
            rows.append((label, entity, len(samples_hit), args.samples, samples_hit))

    render_table(rows, args.samples)
    return 0


if __name__ == "__main__":
    sys.exit(main())
