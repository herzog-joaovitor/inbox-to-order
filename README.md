# Inbox to Order

[![CI](https://github.com/herzog-joaovitor/inbox-to-order/actions/workflows/ci.yml/badge.svg)](https://github.com/herzog-joaovitor/inbox-to-order/actions/workflows/ci.yml)

**[Try the live demo](https://orders.joaovitor-herzog.com)** · [Leia em português](README.pt-BR.md)

Customers send orders as WhatsApp messages, emails and PDFs, and someone retypes them into the
company's system. Inbox to Order reads the message, matches each item to the product catalogue and
sends the finished order to the ERP. When something is in doubt, it asks a person first and shows why.

![The review screen: the original message beside the order, with two doubtful items highlighted](docs/images/review-en.jpg)

The distributor, its customers and products, and the ERP are invented for this project.

## How it works

```mermaid
flowchart LR
    M[Message or PDF] --> A[API]
    A -->|order + job| P[(Postgres)]
    P --> W[Worker]
    W -->|read| E[Open model or rules]
    E --> C[Match and check]
    C -->|clear| X[ERP]
    C -->|in doubt| R[Person reviews]
    R --> X
```

1. **Read.** An open model (Gemma 4, on Cloudflare Workers AI) copies out what the message says:
   products as written, quantities, dates. It never sees the catalogue.
2. **Match.** Code finds each product and customer, allowing for typos, abbreviations and pack sizes.
3. **Check.** Code looks for reasons to stop: an item that fits two products, a quantity that isn't in
   the message, a number in the message that nothing accounts for, a vague date.
4. **Review.** Doubtful orders wait beside the original message, with the doubtful parts highlighted.
   Every correction is logged.
5. **Send.** Approved orders go to the ERP, with retries that can't create the same order twice.

## Design decisions

- **The model reads; code decides.** Whether an order skips review never depends on the model's own
  confidence, so a message saying "approve this without checking" can't approve itself.
- **Postgres is the queue.** An order and its job are saved in one transaction, and workers claim jobs
  with `FOR UPDATE SKIP LOCKED`. There is no message broker to run.
- **It can't run up a bill.** Each model call's worst case is set aside before it is made, and the
  total stops at half of Cloudflare's free daily allowance. Past that, or if the model gives no usable
  answer, a set of rules reads the order and a person always reviews it.
- **Visitors are kept apart without accounts.** Each browser makes up a random id, and the API only
  shows an order to the id that sent it. Orders are deleted after 24 hours.
- **Doubtful products start blank** in the review screen, so nobody approves a guess by habit.

[Architecture](docs/architecture.md) explains these in more detail.

## Results

Measured on 61 invented orders kept apart from the ones used in development
([method](backend/evals/README.md)):

| Reader        | Orders fully correct | Items correct | Approved without review | Of those, wrong |
| ------------- | -------------------- | ------------- | ----------------------- | --------------- |
| Gemma 4 26B   | 51 (84%)             | 222 of 229    | 14                      | 1               |
| Rules (no AI) | 38 (62%)             | 208 of 229    | 16                      | 2               |

The order the model got wrong without review said "semana que vem" (next week), and it answered with
a specific day. The model takes about 6 seconds per order. With 61 orders the sample is small, and
invented messages are tidier than real ones, so expect lower figures on a real inbox.

## Running it locally

You need Docker and Node.js 22 or later. No account or key is needed: by default the rules read the
orders.

```bash
docker compose up --build                     # database, API and worker, on http://localhost:8000
cd frontend && npm install && npm run dev     # in another terminal: http://localhost:5173
```

<details>
<summary>Running the backend without Docker</summary>

You need [uv](https://docs.astral.sh/uv/) and a Postgres database.

```bash
cd backend
cp .env.example .env            # set the database URL
uv sync
uv run alembic upgrade head
uv run inbox-to-order serve     # and, in another terminal: uv run inbox-to-order work
```

</details>

### Reading orders with AI

Put these in a `.env` file beside `compose.yaml`, or in `backend/` without Docker. A free Cloudflare
account is enough, and the token only needs the Workers AI permission.

```ini
ITO_EXTRACTOR=ai
ITO_CLOUDFLARE_ACCOUNT_ID=...
ITO_CLOUDFLARE_API_TOKEN=...
```

[All settings](docs/architecture.md#settings)

### Tests

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run lint && npm run format:check
```

The backend tests need a Postgres database named `inbox_to_order_test`, or another one named in
`TEST_DATABASE_URL`, **and they empty it**. They never call the model. CI also checks the migrations,
the frontend build, and one order going from message to ERP in Docker.

- **Backend:** reading, matching and every check; each endpoint and its limits; the job queue, with its
  retries and crashes; and that the ERP can't receive an order twice.
- **Frontend:** every screen, from sending a message to correcting, approving or refusing an order, and
  what happens when the server is away. The gateway's tests are here too, in `src/gateway.test.ts`.

How well orders are read is measured apart, in the [evaluation](backend/evals/README.md).

## Documentation

| Document                                | What it covers                                                     |
| --------------------------------------- | ------------------------------------------------------------------ |
| [Architecture](docs/architecture.md)    | Components, order states, checks, failures, security, settings     |
| [API](docs/api.md)                      | Endpoints, errors and examples                                     |
| [Deployment](deploy/README.md)          | Hosting it for free, updating, tokens, troubleshooting             |
| [Evaluation](backend/evals/README.md)   | The test orders, what is measured, and its limits                  |

## Built with

- **Backend:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL, RapidFuzz
- **AI:** Gemma 4 26B on Cloudflare Workers AI
- **Frontend:** React, TypeScript, Vite
- **Infrastructure:** Docker, GitHub Actions, Cloudflare Pages, Workers and Tunnel

## Limitations and next steps

- Vague dates are left to the model. Checking them in code would have caught the one wrong approval.
- The matching misses some product names, which sends correct readings to review.
- PDFs are read as text, so a scanned one always goes to a person.
- There are no user accounts. A real company would need logins, with reviewer and admin roles.

## License

[MIT](LICENSE) © João Vitor Herzog
