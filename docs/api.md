# API

Base URL: `https://orders.joaovitor-herzog.com/api`, or `http://localhost:8000/api` locally. Running
locally, FastAPI also serves interactive docs at <http://localhost:8000/docs>.

There are no accounts. Every `/orders` request needs an `X-Visitor` header with a UUID you make up and
reuse, and only sees the orders sent with the same one.

| Method and path                 | What it does                                          |
| ------------------------------- | ----------------------------------------------------- |
| `POST /orders`                  | Sends a message to be read                            |
| `GET /orders`                   | Your latest 100 orders, newest first                  |
| `GET /orders/{id}`              | One order, with its items, flags and corrections      |
| `GET /orders/{id}/document`     | The PDF it came from                                  |
| `POST /orders/{id}/approve`     | Approves it as reviewed, and sends it to the ERP      |
| `POST /orders/{id}/reject`      | Rejects it                                            |
| `GET /catalog`                  | Products and customers                                |
| `GET /samples`                  | The example messages in the web app                   |
| `GET /eval`                     | The saved [evaluation](../backend/evals/README.md) results |
| `GET /health`                   | Whether the API is up, and which reader it uses       |

## Sending an order

`POST /orders` takes a form with `sender` (an email or phone number), and `body` (text), `file` (a PDF)
or both. It answers 202 at once, and the order is read in the background.

```bash
curl http://localhost:8000/api/orders \
  -H "X-Visitor: 7d9f1c1e-3b0a-4c55-9a53-0f6f0f0f2a11" \
  -F sender=compras@paodaserra.example \
  -F "body=2 cx leite integral 1L"
```

```json
{
  "id": 1,
  "status": "received",
  "sender": "compras@paodaserra.example",
  "received_at": "2026-12-22T01:44:59.421372Z",
  "customer_code": null,
  "has_pdf": false,
  "approved_by": null
}
```

## Following it

Ask for `GET /orders/{id}` until `status` is no longer `received`. The states are explained under
[an order's life](architecture.md#an-orders-life), and the `flags` on the order and on each item under
[reading and checking](architecture.md#reading-and-checking). `approved_by` is `auto` or `person`, and
`erp_number` appears once the order is `exported`.

## Reviewing it

An order with the status `needs_review` waits for `approve` or `reject`. To approve, send the whole
order as it should be. Each difference from what was read is saved as a correction.

```bash
curl http://localhost:8000/api/orders/2/approve \
  -H "X-Visitor: 7d9f1c1e-3b0a-4c55-9a53-0f6f0f0f2a11" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_code": "C001",
    "po_number": null,
    "delivery_date": "2026-12-29",
    "lines": [
      { "source_text": "2 cx leite", "sku": "LAT-001", "quantity": 2, "unit": "CX" }
    ]
  }'
```

`po_number`, `delivery_date` and `source_text` are optional. `reject` takes no body.

## Errors

Errors have the shape `{"detail": ...}`, except those marked *gateway*, which are plain text and only
happen on the deployed demo.

| Status | When                                                                                      |
| ------ | ----------------------------------------------------------------------------------------- |
| 404    | No such order for this visitor, or the order has no PDF                                   |
| 409    | The order isn't waiting for review                                                        |
| 411    | The request doesn't say how long its body is (*gateway*)                                  |
| 413    | The message, PDF or request is too large                                                  |
| 415    | The file isn't a readable PDF                                                             |
| 422    | Something is missing or invalid: no `X-Visitor`, an empty message, an unknown product or unit |
| 429    | More than 20 orders in an hour from one address                                           |
| 502    | The server can't be reached (*gateway*)                                                   |
