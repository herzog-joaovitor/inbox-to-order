"""Scores an extractor on the labelled orders.

uv run python evals/run.py --extractor rules
uv run python evals/run.py --extractor claude --limit 5    # costs money: start small
uv run python evals/run.py --extractor rules --sweep       # thresholds, development half only
"""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from statistics import median

import anthropic

from inbox_to_order import pdf, pipeline
from inbox_to_order.config import get_settings
from inbox_to_order.extract import ExtractionFailed, get_extractor, source_text
from inbox_to_order.schemas import Draft, Message

HERE = Path(__file__).parent
RESULTS = HERE.parent / "src" / "inbox_to_order" / "data" / "eval"


def load(split: str) -> list[dict]:
    rows = (HERE / "orders.jsonl").read_text("utf-8").splitlines()
    return [case for case in map(json.loads, rows) if case["split"] == split]


def to_message(case: dict) -> Message:
    return Message(
        sender=case["sender"],
        received_at=case["received_at"],
        text="" if case["as_pdf"] else case["text"],
        pdf=pdf.render(case["text"]) if case["as_pdf"] else None,
    )


def line_keys(lines: list[dict]) -> Counter:
    return Counter((line["sku"], line["quantity"], line["unit"]) for line in lines)


def is_correct(draft: Draft, expected: dict) -> bool:
    got = draft.model_dump(mode="json")
    return all(
        got[f] == expected[f] for f in ("customer_code", "po_number", "delivery_date")
    ) and line_keys(got["lines"]) == line_keys(expected["lines"])


def score(pairs: list[tuple[dict, Draft | None]]) -> dict:
    """`None` is an order the extractor failed on: it goes to a person and counts as wrong."""
    orders = correct = auto = wrong_auto = found = wanted = proposed = 0
    for case, draft in pairs:
        expected = case["expected"]
        orders += 1
        wanted += len(expected["lines"])
        if draft is None:
            continue
        right = is_correct(draft, expected)
        correct += right
        got = line_keys([line.model_dump() for line in draft.lines])
        found += (got & line_keys(expected["lines"])).total()
        proposed += got.total()
        if not draft.needs_review:
            auto += 1
            wrong_auto += not right or expected["must_review"]
    return {
        "orders": orders,
        "orders_correct": correct,
        "lines_wanted": wanted,
        "lines_proposed": proposed,
        "lines_correct": found,
        "auto_approved": auto,
        "wrong_auto_approved": wrong_auto,
    }


def run(cases, extractor, workers):
    def one(case):
        message = to_message(case)
        source = source_text(message)
        try:
            return message, source, extractor.extract(message, source), None
        except (ExtractionFailed, anthropic.APIStatusError, anthropic.APIConnectionError) as error:
            return message, source, None, f"{case['id']}: {error}"

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, cases))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extractor", choices=["rules", "claude"], default="rules")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--limit", type=int, help="only the first N orders; nothing is saved")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--show", action="store_true", help="print every wrong order")
    args = parser.parse_args()

    split = "dev" if args.sweep else args.split
    cases = load(split)[: args.limit]
    outputs = run(cases, get_extractor(args.extractor), args.workers)
    errors = [error for *_, error in outputs if error]

    def drafts(**thresholds):
        return [
            (case, pipeline.build_draft(m, s, r.extraction, **thresholds) if r else None)
            for case, (m, s, r, _) in zip(cases, outputs, strict=True)
        ]

    if args.sweep:
        print("score margin  auto wrong")
        for min_score in (0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9):
            for min_margin in (0.0, 0.02, 0.05, 0.1, 0.15):
                s = score(drafts(min_score=min_score, min_margin=min_margin))
                print(
                    f"{min_score:5} {min_margin:6}  {s['auto_approved']:4} "
                    f"{s['wrong_auto_approved']:5}"
                )
        return

    pairs = drafts()
    usages = [r.usage for _, _, r, _ in outputs if r]
    settings = get_settings()
    report = {
        "extractor": args.extractor,
        "model": settings.claude_model if args.extractor == "claude" else None,
        "effort": settings.claude_effort if args.extractor == "claude" else None,
        "date": str(date.today()),
        "split": split,
        **score(pairs),
        "failed": len(errors),
        "cost_per_order_usd": sum(u.cost_usd for u in usages) / max(len(usages), 1),
        "median_seconds": median(u.seconds for u in usages) if usages else None,
        "by_kind": {
            kind: score([p for p in pairs if p[0]["kind"] == kind])
            for kind in sorted({c["kind"] for c in cases})
        },
    }
    print(json.dumps(report, indent=2))
    for error in errors:
        print("FAILED", error)
    if args.show:
        for case, draft in pairs:
            if draft and (not is_correct(draft, case["expected"])):
                auto = "AUTO-APPROVED" if not draft.needs_review else "review"
                print(
                    f"\n--- {case['id']} ({auto})\n{case['text']}\nexpected {case['expected']}\n"
                    f"got {draft.model_dump_json()}"
                )
    if args.limit is None and split == "test":
        RESULTS.mkdir(exist_ok=True)
        name = settings.claude_model if args.extractor == "claude" else "rules"
        (RESULTS / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
