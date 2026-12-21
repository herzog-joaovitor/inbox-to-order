"""The API and worker together, on a real Postgres."""

from datetime import UTC, datetime, timedelta

import httpx2 as httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from inbox_to_order.db import ErpOrder, ExtractionRun, Job, Order, get_engine
from inbox_to_order.extract import ExtractionFailed
from inbox_to_order.pdf import render
from inbox_to_order.worker import claim, run_one

CLEAN = {"sender": "compras@paodaserra.example", "body": "2 cx leite integral 1L\n3 azeite"}
UNCLEAR = {"sender": "compras@paodaserra.example", "body": "2 cx leite\n3 azeite"}


def submit(client, data, **kwargs) -> int:
    response = client.post("/api/orders", data=data, **kwargs)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def reviewed(order, **changes):
    lines = [{k: x[k] for k in ("source_text", "sku", "quantity", "unit")} for x in order["lines"]]
    lines[0] |= {"sku": "LAT-001", "unit": "CX"}
    return {"customer_code": order["customer_code"], "lines": lines} | changes


@pytest.fixture
def erp(client):
    """Sends the worker's ERP calls to the app under test."""

    def post(url, **kwargs):
        kwargs.pop("timeout")
        response = client.post("/erp/orders", **kwargs)
        request = httpx.Request("POST", url)
        return httpx.Response(response.status_code, content=response.content, request=request)

    return post


def test_clean_order_goes_straight_through(client, db, erp):
    order_id = submit(client, CLEAN)
    assert run_one(db)
    assert client.get(f"/api/orders/{order_id}").json()["status"] == "approved"
    assert run_one(db, post=erp)
    order = client.get(f"/api/orders/{order_id}").json()
    assert (order["status"], order["approved_by"]) == ("exported", "auto")
    assert order["erp_number"] == "ERP-000001"
    assert not run_one(db)


def test_review_logs_corrections(client, db, erp):
    order_id = submit(client, UNCLEAR)
    run_one(db)
    order = client.get(f"/api/orders/{order_id}").json()
    assert order["status"] == "needs_review"

    url = f"/api/orders/{order_id}/approve"
    response = client.post(url, json=reviewed(order, po_number="77"))
    assert response.status_code == 200, response.text
    fields = [(c["field"], c["after"]) for c in response.json()["corrections"]]
    assert ("po_number", "77") in fields
    assert ("line", "2 CX LAT-001") in fields
    assert client.post(url, json=reviewed(order)).status_code == 409  # only once

    run_one(db, post=erp)
    assert db.scalar(select(ErpOrder)).payload["po_number"] == "77"


@pytest.mark.parametrize(
    "changes",
    [
        {"customer_code": "C999"},
        {"lines": []},
        {"lines": [{"sku": "LAT-001", "quantity": 0, "unit": "CX"}]},
        {"lines": [{"sku": "LAT-001", "quantity": 1, "unit": "KG"}]},
    ],
)
def test_invalid_reviews_are_refused(client, db, changes):
    order_id = submit(client, UNCLEAR)
    run_one(db)
    order = client.get(f"/api/orders/{order_id}").json()
    response = client.post(f"/api/orders/{order_id}/approve", json=reviewed(order, **changes))
    assert response.status_code == 422


def test_windows_line_endings(client, db):
    order_id = submit(client, CLEAN | {"body": "2 cx leite integral 1L\r\n3 azeite"})
    run_one(db)
    lines = client.get(f"/api/orders/{order_id}").json()["lines"]
    assert [line["source_text"] for line in lines] == ["2 cx leite integral 1L", "3 azeite"]


def test_tomorrow_is_the_customers_tomorrow(client, db):
    order_id = submit(client, CLEAN | {"body": "3 azeite\npra amanhã"})
    # 22:30 on the 9th in Brazil is already the 10th in UTC.
    db.get(Order, order_id).received_at = datetime(2026, 11, 10, 1, 30, tzinfo=UTC)
    db.commit()
    run_one(db)
    assert client.get(f"/api/orders/{order_id}").json()["delivery_date"] == "2026-11-10"


def test_reject(client, db):
    order_id = submit(client, UNCLEAR)
    run_one(db)
    assert client.post(f"/api/orders/{order_id}/reject").json()["status"] == "rejected"
    assert not run_one(db)


def test_pdf_upload(client, db):
    text = "PEDIDO DE COMPRA 881\n\nAzeite extravirgem 500ml | 6 | UN"
    files = {"file": ("pedido.pdf", render(text), "application/pdf")}
    order_id = submit(client, {"sender": CLEAN["sender"]}, files=files)
    run_one(db)
    order = client.get(f"/api/orders/{order_id}").json()
    assert order["po_number"] == "881"
    assert order["lines"][0]["sku"] == "OLE-002"
    assert client.get(f"/api/orders/{order_id}/document").content.startswith(b"%PDF")


def test_bad_uploads(client):
    files = {"file": ("x.pdf", b"not a pdf", "application/pdf")}
    assert client.post("/api/orders", data={"sender": "a"}, files=files).status_code == 415
    assert client.post("/api/orders", data={"sender": "a", "body": " "}).status_code == 422
    assert client.post("/api/orders", data={"sender": "a", "body": "x" * 10_001}).status_code == 413


def test_erp_is_idempotent(client):
    body = {"customer_code": "C001", "lines": [{"sku": "LAT-001", "quantity": 1, "unit": "CX"}]}
    headers = {"Idempotency-Key": "k"}
    first, second = (client.post("/erp/orders", json=body, headers=headers) for _ in range(2))
    assert first.json() == second.json()


class Broken:
    def extract(self, message, source):
        raise ExtractionFailed("nope")


def test_failed_jobs_retry_then_give_up(client, db):
    order_id = submit(client, CLEAN)
    for attempt in (1, 2, 3):
        assert run_one(db, extractor=Broken())
        job = db.scalar(select(Job))
        assert job.attempts == attempt
        assert not run_one(db)  # not due yet
        job.run_after = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert job.status == "failed"
    assert client.get(f"/api/orders/{order_id}").json()["status"] == "failed"


def test_two_workers_never_take_the_same_job(client, db):
    submit(client, CLEAN)
    held = db.scalar(select(Job).with_for_update())
    with Session(get_engine()) as other:
        assert claim(other) is None
    db.commit()
    with Session(get_engine()) as other:
        assert claim(other).id == held.id


def test_job_of_a_dead_worker_is_picked_up(client, db):
    submit(client, CLEAN)
    claim(db).started_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert run_one(db)


def test_over_budget_falls_back_to_rules_and_review(client, db, settings):
    first = submit(client, CLEAN)
    db.add(ExtractionRun(order_id=first, model="claude-opus-5-6", input_tokens=1, output_tokens=1,
                         cost_usd=5, seconds=1))  # fmt: skip
    db.commit()
    settings.extractor = "claude"
    run_one(db, settings)
    db.expire_all()
    order = db.get(Order, first)
    assert order.status == "needs_review"
    assert order.flags == ["over_budget"]
    assert order.extractions[-1].model == "rules"


def test_static_data(client):
    assert len(client.get("/api/catalog").json()["products"]) == 38
    assert client.get("/api/samples").json()
    assert client.get("/api/eval").json()[0]["extractor"] == "rules"
