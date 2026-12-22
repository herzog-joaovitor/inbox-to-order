# Architecture

- [Components](#components)
- [An order's life](#an-orders-life)
- [Reading and checking](#reading-and-checking)
- [When something fails](#when-something-fails)
- [Data](#data)
- [Security and limits](#security-and-limits)
- [Settings](#settings)
- [Where things are](#where-things-are)

## Components

| Component     | Role                                                                                     |
| ------------- | ---------------------------------------------------------------------------------------- |
| **Web app**   | React. Sends messages, follows their progress and is where a person reviews orders.      |
| **Gateway**   | A Cloudflare Worker, the only way to the API once deployed. Adds the visitor's address.  |
| **API**       | FastAPI. Validates and saves; it never reads an order itself, so requests stay fast.     |
| **Worker**    | A second process of the same code. Reads orders, checks them and sends them to the ERP.  |
| **Postgres**  | Orders, the job queue and the daily AI allowance.                                        |
| **Mock ERP**  | A strict endpoint standing in for a company's system. It is part of the API process.     |

Locally there is no gateway: Vite passes `/api` straight to the API. [Deployment](../deploy/README.md)
shows how the parts are hosted.

## An order's life

```mermaid
stateDiagram-v2
    [*] --> received
    received --> needs_review: any doubt
    received --> approved: no doubts
    needs_review --> approved: a person approves
    needs_review --> rejected: a person rejects
    approved --> exported: the ERP accepts it
    received --> failed: can't be read
    approved --> failed: the ERP keeps failing
    exported --> [*]
    rejected --> [*]
    failed --> [*]
```

Each automatic step is a job: `extract` reads an order and `export` sends it. A job is added in the same
transaction as the change that calls for it, so an order can't be saved without its job, or the
reverse. Workers claim jobs with `FOR UPDATE SKIP LOCKED`, so several can run at once.

## Reading and checking

There are two readers, and both produce the same structure (`Extraction` in `schemas.py`):

- **AI** calls an open model with the message as text. The expected JSON is described in the prompt
  rather than enforced by Cloudflare's JSON mode, which made this model pad its answers until it ran
  out of tokens. Pydantic validates the answer either way.
- **Rules** are regular expressions that understand tidy lists. They are the baseline in the
  evaluation, and the fallback when the model isn't available.

Then `pipeline.py` matches products and customers, and collects every reason for a person to look. An
order with at least one of these goes to review:

| Flag                     | Meaning                                                              |
| ------------------------ | -------------------------------------------------------------------- |
| `not_an_order`           | It reads as a question, cancellation or complaint                    |
| `customer_unknown`       | Neither the sender nor the name given is a customer                  |
| `customer_mismatch`      | The name given isn't the sender's                                    |
| `date_unclear`           | A delivery date was asked for, but not a single clear day            |
| `date_past`              | The delivery date is before the message                              |
| `po_not_in_source`       | The customer's order number isn't in the message                     |
| `no_lines`               | No items were found                                                  |
| `duplicate_product`      | The same product appears more than once                              |
| `unread_numbers`         | The message has a number no field accounts for: perhaps a missed item |
| `extractor_doubt`        | The model raised a doubt. It can ask for review, never waive it      |
| `ai_unavailable`         | The rules read it because the model couldn't                         |
| `line_not_in_source`     | The item's text isn't in the message                                 |
| `product_unknown`        | No product matches well enough                                       |
| `product_ambiguous`      | Two products match almost equally                                    |
| `quantity_missing`       | No quantity, or not above zero                                       |
| `quantity_not_in_source` | The quantity isn't in the item's text                                |
| `unit_not_sold`          | The product isn't sold in that unit                                  |
| `large_line`             | The line is worth more than R$ 10,000                                |
| `quantity_not_whole`     | Part of a unit, for something not sold by weight                     |

The matching thresholds were chosen on development orders only: see the
[evaluation](../backend/evals/README.md#thresholds).

## When something fails

| What happens                                  | Result                                                                      |
| --------------------------------------------- | --------------------------------------------------------------------------- |
| The model is down or answers with bad data    | The rules read the order, and a person always reviews it                    |
| The daily AI allowance runs out               | The same, until midnight UTC                                                |
| A job raises an error                         | It is tried 3 times in all, after 5 and then 20 seconds; then the order fails |
| A worker dies in the middle of a job          | Another run picks the job up after 10 minutes                               |
| The ERP accepts an order but its reply is lost | The retry sends the same `Idempotency-Key` and gets the same ERP number     |
| Two decisions arrive for the same order       | The row is locked; the second gets a 409                                    |
| The server is unreachable                     | The gateway answers 502, and the web app says so and keeps trying           |

## Data

| Table             | Holds                                                                                |
| ----------------- | ------------------------------------------------------------------------------------ |
| `orders`          | The message, its PDF, the order read from it, its flags and its state                |
| `order_lines`     | Items: the customer's words, the product, quantity, unit and match score             |
| `corrections`     | Each thing a reviewer changed, before and after                                      |
| `extraction_runs` | Which reader ran, how long it took, and its tokens and neurons                       |
| `jobs`            | The queue                                                                            |
| `ai_usage`        | Neurons used per day (UTC)                                                           |
| `erp_orders`      | The mock ERP's own table. Nothing else in the app reads it                           |

Alembic manages the schema, and CI fails if the migrations and models disagree. The catalogue (38
products, 12 customers) is JSON in `backend/src/inbox_to_order/data/`.

## Security and limits

- **Prompt injection.** The model has no tools and doesn't see the catalogue, and its output is only
  data for the checks. The worst a hostile message can do is describe an order that has to pass them.
- **Access.** Knowing a visitor id is what gives access to its orders. It is a random UUID kept in the
  browser. That suits a demo with invented data, not a company's real orders.
- **Network.** Deployed, the API has no public address. The gateway forwards only `/api/`, so the mock
  ERP and the interactive API docs stay private.
- **Rate limit.** 20 orders an hour per address, counting an IPv6 /64 as one. The gateway always
  overwrites the address header, so it can't be faked. The counts are in memory, because there is one
  API process; running several would need a shared store.
- **Input.** Up to 10,000 characters of text, and PDFs of up to 2 MB and 5 pages.
- **AI cost.** 200 neurons are set aside before each call, more than any call can use, and the unused
  part is returned afterwards. Calls stop at 5,000 a day; Cloudflare gives 10,000 free.
- **Retention.** Orders and everything attached to them are deleted after 24 hours.

## Settings

Environment variables, read by `config.py`. All are optional except where noted.

| Variable                    | Default                                | Purpose                                      |
| --------------------------- | -------------------------------------- | -------------------------------------------- |
| `ITO_DATABASE_URL`          | A local `inbox_to_order` database      | Postgres connection                          |
| `ITO_EXTRACTOR`             | `rules`                                | `rules` or `ai`                              |
| `ITO_CLOUDFLARE_ACCOUNT_ID` | Empty                                  | Required for `ai`                            |
| `ITO_CLOUDFLARE_API_TOKEN`  | Empty                                  | Required for `ai`. Workers AI permission     |
| `ITO_AI_MODEL`              | `@cf/google/gemma-4-26b-a4b-it`        | Any chat model on Workers AI                 |
| `ITO_DAILY_NEURONS`         | `5000`                                 | Daily AI limit                               |
| `ITO_AUTO_APPROVE`          | `true`                                 | `false` sends every order to a person        |
| `ITO_MAX_TEXT_CHARS`        | `10000`                                | Longest message, and longest text in a PDF   |
| `ITO_MAX_PDF_BYTES`         | `2000000`                              | Largest PDF                                  |
| `ITO_MAX_PDF_PAGES`         | `5`                                    | Longest PDF                                  |
| `ITO_ORDERS_PER_HOUR`       | `20`                                   | Orders per address                           |
| `ITO_KEEP_HOURS`            | `24`                                   | How long orders are kept                     |
| `ITO_ERP_URL`               | `http://localhost:8000/erp/orders`     | Where approved orders are sent               |
| `ITO_JOB_MAX_ATTEMPTS`      | `3`                                    | Tries before a job fails                     |

The two Compose files pass on only the settings they need. To change another one, add it under
`environment` there. A new `ITO_AI_MODEL` should be [measured](../backend/evals/README.md) first.

## Where things are

```text
backend/
  src/inbox_to_order/
    api.py         HTTP endpoints
    worker.py      Job queue, and the steps each job runs
    extract.py     The two readers
    prompt.py      What the model is told
    pipeline.py    The checks: whether an order needs a person
    catalog.py     Product and customer matching
    text.py        Numbers, units and spelling
    limits.py      AI allowance, rate limit, clean-up
    erp.py         The mock ERP
    db.py          Tables
  alembic/         Migrations
  evals/           Test orders and scoring
  tests/
frontend/
  src/             The web app
  functions/       Passes /api to the gateway on Cloudflare Pages
gateway/           The Cloudflare Worker in front of the API
deploy/            Compose file and setup script for a server
compose.yaml       Local use
```
