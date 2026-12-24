"""The API and worker together, on a real Postgres."""

import time
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

import httpx2 as httpx
import pytest
from pypdf import PdfWriter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from inbox_to_order.db import AIUsage, ErpOrder, Job, Order, get_engine
from inbox_to_order.extract import ExtractionFailed, Result, RulesExtractor, Usage
from inbox_to_order.limits import RESERVED, RateLimiter, delete_old_orders
from inbox_to_order.pdf import render
from inbox_to_order.worker import claim, run_forever, run_one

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
        {"lines": [{"sku": "NOPE-1", "quantity": 1, "unit": "CX"}]},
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


def test_pdfs_too_big_to_read(client):
    pages = PdfWriter()
    for _ in range(6):
        pages.add_blank_page(100, 100)
    six_pages = BytesIO()
    pages.write(six_pages)
    for pdf in (
        b"%PDF" + b"x" * 2_000_000,
        six_pages.getvalue(),
        render(("2 cx leite " * 15 + "\n") * 70),
    ):
        files = {"file": ("x.pdf", pdf, "application/pdf")}
        assert client.post("/api/orders", data={"sender": "a"}, files=files).status_code == 413


def test_a_pdf_that_breaks_while_reading_fails_at_once(client, db):
    files = {"file": ("x.pdf", render("6 azeite"), "application/pdf")}
    order_id = submit(client, {"sender": "a"}, files=files)
    db.get(Order, order_id).pdf = b"damaged"
    db.commit()
    run_one(db)
    order = client.get(f"/api/orders/{order_id}").json()
    assert (order["status"], order["error"]) == ("failed", "extract_failed")
    assert not run_one(db)  # trying again would give the same


def test_an_order_needs_a_document_to_open_and_a_review_to_approve(client, db):
    order_id = submit(client, UNCLEAR)
    run_one(db)
    assert client.get(f"/api/orders/{order_id}/document").status_code == 404
    assert client.post(f"/api/orders/{order_id}/approve").status_code == 422
    assert client.get(f"/api/orders/{order_id}").json()["status"] == "needs_review"


@pytest.mark.parametrize(
    "changes",
    [
        {"customer_code": "C999"},
        {"lines": [{"sku": "NOPE-1", "quantity": 1, "unit": "CX"}]},
        {"lines": [{"sku": "LAT-001", "quantity": 1, "unit": "KG"}]},
    ],
)
def test_erp_refuses_what_it_does_not_know(client, db, changes):
    body = {"customer_code": "C001", "lines": [{"sku": "LAT-001", "quantity": 1, "unit": "CX"}]}
    response = client.post("/erp/orders", json=body | changes, headers={"Idempotency-Key": "k"})
    assert response.status_code == 422
    assert db.scalar(select(func.count()).select_from(ErpOrder)) == 0


def test_erp_is_idempotent(client):
    body = {"customer_code": "C001", "lines": [{"sku": "LAT-001", "quantity": 1, "unit": "CX"}]}
    headers = {"Idempotency-Key": "k"}
    first, second = (client.post("/erp/orders", json=body, headers=headers) for _ in range(2))
    assert first.json() == second.json()


def test_failed_jobs_retry_then_give_up(client, db):
    def down(url, **kwargs):
        raise httpx.ConnectError("down")

    order_id = submit(client, CLEAN)
    run_one(db)
    for attempt in (1, 2, 3):
        assert run_one(db, post=down)
        job = db.scalar(select(Job).where(Job.kind == "export"))
        assert job.attempts == attempt
        assert not run_one(db)  # not due yet
        job.run_after = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert job.status == "failed"
    assert client.get(f"/api/orders/{order_id}").json()["error"] == "export_failed"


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


class Reader:
    """Stands in for the model: answers as the rules would, or fails."""

    def __init__(self, neurons=6.0, fails=False):
        self.neurons, self.fails, self.calls = neurons, fails, 0

    def extract(self, message, source):
        self.calls += 1
        usage = Usage(model="open-model", neurons=self.neurons)
        if self.fails:
            raise ExtractionFailed("nope", usage)
        return Result(RulesExtractor().extract(message, source).extraction, usage)


def neurons_today(db):
    return db.scalar(select(AIUsage.neurons).execution_options(populate_existing=True))


def test_ai_reads_and_its_use_is_counted(client, db, settings):
    settings.extractor = "ai"
    order_id = submit(client, CLEAN)
    run_one(db, settings, extractor=Reader())
    order = client.get(f"/api/orders/{order_id}").json()
    assert (order["status"], order["extractions"][0]["model"]) == ("approved", "open-model")
    assert neurons_today(db) == 6


def test_a_failed_reading_falls_back_to_rules_and_review(client, db, settings):
    settings.extractor = "ai"
    order_id = submit(client, CLEAN)
    run_one(db, settings, extractor=Reader(fails=True))
    order = client.get(f"/api/orders/{order_id}").json()
    assert (order["status"], order["flags"]) == ("needs_review", ["ai_unavailable"])
    assert order["extractions"][0]["model"] == "rules"
    assert neurons_today(db) == 6  # the failed call used some of the allowance too


def test_the_allowance_is_never_passed(client, db, settings):
    settings.extractor, settings.daily_neurons = "ai", RESERVED + 10
    reader = Reader(neurons=11)
    for flags in ([], ["ai_unavailable"]):
        order_id = submit(client, UNCLEAR)
        run_one(db, settings, extractor=reader)
        assert client.get(f"/api/orders/{order_id}").json()["flags"] == flags
    # 11 used, so another worst case (200) could end above 210: the model wasn't called again.
    assert reader.calls == 1


def test_visitors_only_see_their_own_orders(client, db):
    order_id = submit(client, UNCLEAR)
    run_one(db)
    assert len(client.get("/api/orders").json()) == 1
    client.headers["X-Visitor"] = str(uuid4())
    assert client.get("/api/orders").json() == []
    assert client.get(f"/api/orders/{order_id}").status_code == 404
    assert client.get(f"/api/orders/{order_id}/document").status_code == 404
    assert client.post(f"/api/orders/{order_id}/reject").status_code == 404
    del client.headers["X-Visitor"]
    assert client.get("/api/orders").status_code == 422


def test_too_many_orders_from_one_address(client):
    client.app.state.limiter = RateLimiter(1)
    submit(client, CLEAN)
    assert client.post("/api/orders", data=CLEAN).status_code == 429
    submit(client, CLEAN, headers={"X-Client-Address": "192.0.2.1"})


def test_rate_limiter_by_network_and_time():
    limiter = RateLimiter(1, window=0.05)
    assert limiter.allow("2001:db8::1")
    assert not limiter.allow("2001:db8::2")  # same home
    assert limiter.allow("2001:db8:1::1")
    assert limiter.allow("192.0.2.1")
    time.sleep(0.06)
    assert limiter.allow("2001:db8::1")
    assert len(limiter.seen) == 1  # old addresses are forgotten


def test_old_orders_are_deleted(client, db, erp):
    old = submit(client, CLEAN)
    run_one(db)
    run_one(db, post=erp)
    recent = submit(client, CLEAN)
    db.get(Order, old).received_at = datetime.now(UTC) - timedelta(hours=25)
    db.commit()
    assert delete_old_orders(db, timedelta(hours=24)) == 1
    assert [o["id"] for o in client.get("/api/orders").json()] == [recent]
    assert db.scalar(select(func.count()).select_from(ErpOrder)) == 0


def test_worker_cleans_up_then_works_until_nothing_is_left(client, db, monkeypatch):
    old, *waiting = (submit(client, UNCLEAR) for _ in range(3))
    db.get(Order, old).received_at = datetime.now(UTC) - timedelta(hours=25)
    db.commit()

    class Idle(Exception):
        pass

    def sleep(seconds):
        raise Idle

    monkeypatch.setattr("inbox_to_order.worker.time.sleep", sleep)
    with pytest.raises(Idle):
        run_forever()
    orders = client.get("/api/orders").json()
    assert {o["id"]: o["status"] for o in orders} == dict.fromkeys(waiting, "needs_review")


def test_static_data(client):
    assert len(client.get("/api/catalog").json()["products"]) == 38
    assert client.get("/api/samples").json()
    assert {r["extractor"] for r in client.get("/api/eval").json()} == {"rules", "ai"}
