# Test orders

`orders.jsonl` holds 122 labelled orders: 100 from templates (lists, running text, emails, tables and
PDFs) and 22 written by hand (corrections, quantities in words, ambiguous products, cancellations, a
prompt injection). Customers, products and messages are all invented.

Half are for **development**, half for **testing**. The two halves write products differently
(`WRITTEN` in `build_dataset.py`), so nothing is judged on wording it was tuned on. Look only at the
development half when changing prompts, rules or thresholds.

```bash
uv run python evals/run.py --split dev --show            # develop: prints each wrong order
uv run python evals/run.py --sweep                       # thresholds, on the development half
uv run python evals/run.py                               # test: saves the result the app shows
uv run python evals/run.py --extractor ai --split dev    # the model: uses the daily allowance
```

## What is measured

- **Wrong orders approved without review**: the number that matters. An order counts as wrong if any
  field or line differs from the label, or if the label says a person must look at it.
- **Orders fully correct** and **items correct**, reviewed or not.
- **Time per order**, and neurons: the unit of Cloudflare's free daily allowance.

An order the extractor fails on counts as wrong, and as not approved.

## Thresholds

`MIN_SCORE` is 0.75. On the development half, results are identical from 0.6 to 0.85, and at 0.9 more
orders go to review with nothing gained, so 0.75 sits mid-range. `MIN_MARGIN` (0.05) made no difference
there: too few development orders have two near-equal products. It is a judgement, not a measurement.

## Limits

- Template orders are tidier than real ones, which flatters the rules. Read the handwritten score too.
- With 61 test orders, one order is 1.6 points. Small differences between extractors mean little.
