# Inbox to Order

Customers send orders as WhatsApp messages, emails and PDFs, and someone retypes them into the
company's system. Inbox to Order reads the message, matches each item to the product catalogue and
sends the finished order to the ERP. When something is in doubt, it asks a person first and shows why.

> In development. It runs end to end locally; it isn't deployed yet, and Claude's accuracy hasn't been
> measured yet.

## How it works

```mermaid
flowchart LR
    M[Message or PDF] --> A[FastAPI]
    A -->|order + job| P[(Postgres)]
    P --> W[Worker]
    W -->|read| E[Claude or rules]
    E --> C[Match and check]
    C -->|clear| X[ERP]
    C -->|in doubt| R[Person reviews]
    R --> X
```

1. **Read.** Claude, or a set of rules, copies out what the message says: products as written,
   quantities, dates. It never sees the catalogue.
2. **Match.** Code finds each product and customer, allowing for typos, abbreviations and pack sizes.
3. **Check.** Code looks for reasons to stop: a product that fits two items, a quantity or line that
   isn't in the message, a number in the message that nothing accounts for, a vague date.
4. **Review.** Doubtful orders wait beside the original message, with the doubtful parts highlighted.
   Every correction is logged.
5. **Send.** Approved orders go to a mock ERP, with retries that can't create the same order twice.

## Design decisions

- **The model reads; code decides.** Whether an order skips review never depends on the model's own
  confidence, so a message saying "approve this without checking" can't approve itself.
- **Postgres is the queue.** Workers claim jobs with `FOR UPDATE SKIP LOCKED`. An order and its job are
  saved in one transaction, with no message broker to run.
- **Spending has a limit.** Every call's cost is stored. Once the day's budget is reached, orders are
  read by the rules and always reviewed.
- **Doubtful products start blank** in the review screen, so nobody approves a guess by habit.

## Results

On 61 held-out test orders ([how it's measured](backend/evals/README.md)):

| Reader        | Orders fully correct | Approved without review | Of those, wrong |
| ------------- | -------------------- | ----------------------- | --------------- |
| Rules (no AI) | 38 (62%)             | 16                      | 2               |
| Claude        | not measured yet     |                         |                 |

## Running it

With Docker and Node.js 22+:

```bash
docker compose up --build                     # database, API and worker, on http://localhost:8000
cd frontend && npm install && npm run dev     # http://localhost:5173
```

Or without Docker for the backend, with [uv](https://docs.astral.sh/uv/) and a Postgres of your own:

```bash
cd backend
cp .env.example .env            # set the database URL
uv sync
uv run alembic upgrade head
uv run inbox-to-order serve     # and, in another terminal: uv run inbox-to-order work
```

It reads orders with the rules by default. To use Claude, set `ITO_EXTRACTOR=claude` and sign in:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

In Docker, pass `ANTHROPIC_API_KEY`.

### Tests

```bash
cd backend && uv run pytest && uv run ruff check .   # needs a Postgres database, inbox_to_order_test
cd frontend && npm test && npm run lint
```

The tests empty the database named in `TEST_DATABASE_URL`. They never call the Claude API.

## Next

- [ ] Measure Claude on the test orders
- [ ] Separate visitors' orders, and limit requests per visitor, before opening a public demo
- [ ] Login, with reviewer and admin roles
- [ ] Deploy

## Stack

Python, FastAPI, SQLAlchemy, Postgres, Claude API · React, TypeScript, Vite · Docker, GitHub Actions
