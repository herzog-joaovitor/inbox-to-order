import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import erp
from .catalog import DATA, Customer, Product, get_catalog
from .config import get_settings
from .db import Correction, Order, OrderLine, get_session
from .extract import pdf_page_count, pdf_text
from .limits import RateLimiter
from .worker import enqueue

router = APIRouter(prefix="/api")
Db = Annotated[Session, Depends(get_session)]
# A random id the browser makes up and keeps. Knowing it is what gives access to its orders.
Visitor = Annotated[UUID, Header(alias="X-Visitor")]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LineOut(Out):
    source_text: str
    sku: str | None
    quantity: float | None
    unit: str | None
    match_score: float | None
    flags: list[str]


class CorrectionOut(Out):
    field: str
    before: str | None
    after: str | None


class RunOut(Out):
    model: str
    input_tokens: int
    output_tokens: int
    neurons: float
    seconds: float


class OrderSummary(Out):
    id: int
    status: str
    sender: str
    received_at: datetime
    customer_code: str | None
    has_pdf: bool
    approved_by: str | None


class OrderOut(OrderSummary):
    body: str
    source: str
    po_number: str | None
    delivery_date: date | None
    flags: list[str]
    doubts: list[str]
    erp_number: str | None
    error: str | None
    lines: list[LineOut]
    corrections: list[CorrectionOut]
    extractions: list[RunOut]


class LineIn(BaseModel):
    source_text: str = ""
    sku: str
    quantity: float = Field(gt=0, le=100_000)
    unit: str


class OrderIn(BaseModel):
    """The whole order as the reviewer leaves it."""

    customer_code: str
    po_number: str | None = Field(default=None, max_length=50)
    delivery_date: date | None = None
    lines: list[LineIn] = Field(min_length=1, max_length=200)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "extractor": get_settings().extractor}


@router.get("/catalog")
def catalog() -> dict[str, list[Product] | list[Customer]]:
    return {"products": get_catalog().products, "customers": get_catalog().customers}


@router.get("/samples")
def samples() -> list[dict]:
    return json.loads((DATA / "samples.json").read_text("utf-8"))


@router.get("/eval")
def eval_results() -> list[dict]:
    """The saved test results: one per extractor that has been measured."""
    return [json.loads(p.read_text("utf-8")) for p in sorted((DATA / "eval").glob("*.json"))]


@router.post("/orders", status_code=202)
def create_order(
    request: Request,
    db: Db,
    visitor: Visitor,
    sender: Annotated[str, Form(min_length=1, max_length=200)],
    body: Annotated[str, Form()] = "",
    file: UploadFile | None = None,
) -> OrderSummary:
    settings = get_settings()
    if not request.app.state.limiter.allow(request.client.host if request.client else ""):
        raise HTTPException(429, "Too many orders from this address. Try again in an hour.")
    body = body.replace("\r\n", "\n")  # browsers send forms with Windows line endings
    if len(body) > settings.max_text_chars:
        raise HTTPException(413, "Message too long")
    pdf = file.file.read(settings.max_pdf_bytes + 1) if file else None
    if pdf:
        if len(pdf) > settings.max_pdf_bytes:
            raise HTTPException(413, "File too large")
        try:
            pages = pdf_page_count(pdf)
        except PyPdfError as error:
            raise HTTPException(415, "Not a readable PDF") from error
        if pages > settings.max_pdf_pages:
            raise HTTPException(413, "Too many pages")
        if len(pdf_text(pdf)) > settings.max_text_chars:
            raise HTTPException(413, "Too much text")
    if not pdf and not body.strip():
        raise HTTPException(422, "Empty message")
    # Postgres text can't hold NUL characters.
    order = Order(
        visitor=visitor,
        sender=sender.replace("\0", ""),
        body=body.replace("\0", ""),
        pdf=pdf,
        has_pdf=bool(pdf),
    )
    db.add(order)
    db.flush()
    enqueue(db, "extract", order)
    db.commit()
    return OrderSummary.model_validate(order)


@router.get("/orders")
def list_orders(db: Db, visitor: Visitor) -> list[OrderSummary]:
    orders = db.scalars(
        select(Order).where(Order.visitor == visitor).order_by(Order.id.desc()).limit(100)
    )
    return [OrderSummary.model_validate(o) for o in orders]


def find(db: Session, visitor: UUID, order_id: int, lock: bool = False) -> Order:
    query = (
        select(Order)
        .where(Order.id == order_id, Order.visitor == visitor)
        .options(
            selectinload(Order.lines),
            selectinload(Order.corrections),
            selectinload(Order.extractions),
        )
    )
    order = db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise HTTPException(404, "No such order")
    return order


@router.get("/orders/{order_id}")
def get_order(order_id: int, db: Db, visitor: Visitor) -> OrderOut:
    return OrderOut.model_validate(find(db, visitor, order_id))


@router.get("/orders/{order_id}/document")
def get_document(order_id: int, db: Db, visitor: Visitor) -> Response:
    order = find(db, visitor, order_id)
    if not order.pdf:
        raise HTTPException(404, "This order has no document")
    return Response(order.pdf, media_type="application/pdf")


@router.post("/orders/{order_id}/{decision}")
def decide(
    order_id: int,
    decision: Literal["approve", "reject"],
    db: Db,
    visitor: Visitor,
    reviewed: OrderIn | None = None,
) -> OrderOut:
    order = find(db, visitor, order_id, lock=True)
    if order.status != "needs_review":
        raise HTTPException(409, f"This order is {order.status}, not waiting for review")
    if decision == "reject":
        order.status = "rejected"
    else:
        if reviewed is None:
            raise HTTPException(422, "Send the reviewed order")
        check(reviewed)
        apply(db, order, reviewed)
        order.status, order.approved_by = "approved", "person"
        enqueue(db, "export", order)
    db.commit()
    db.expire_all()
    return OrderOut.model_validate(find(db, visitor, order_id))


def check(reviewed: OrderIn) -> None:
    catalog = get_catalog()
    if reviewed.customer_code not in catalog.customer_by_code:
        raise HTTPException(422, "Unknown customer")
    for line in reviewed.lines:
        product = catalog.by_sku.get(line.sku)
        if product is None:
            raise HTTPException(422, f"Unknown product {line.sku}")
        if line.unit not in product.units:
            raise HTTPException(422, f"{line.sku} is not sold in {line.unit}")


def apply(db: Session, order: Order, reviewed: OrderIn) -> None:
    """Saves the reviewer's version and logs each difference."""

    def log(field: str, before, after) -> None:
        if before != after:
            before, after = (None if v is None else str(v) for v in (before, after))
            db.add(Correction(order_id=order.id, field=field, before=before, after=after))

    for field in ("customer_code", "po_number", "delivery_date"):
        log(field, getattr(order, field), getattr(reviewed, field))
        setattr(order, field, getattr(reviewed, field))

    def describe(line) -> str:
        quantity = "?" if line.quantity is None else f"{line.quantity:g}"
        return f"{quantity} {line.unit or '?'} {line.sku or '?'}"

    old = {line.source_text: line for line in order.lines}
    new_lines = []
    for i, line in enumerate(reviewed.lines):
        before = old.pop(line.source_text, None)
        new = OrderLine(position=i, **line.model_dump())
        if before is not None:
            new.match_score, new.flags = before.match_score, before.flags
        log("line", describe(before) if before else None, describe(new))
        new_lines.append(new)
    for removed in old.values():
        log("line", describe(removed), None)
    order.lines = new_lines


def create_app() -> FastAPI:
    app = FastAPI(title="Inbox to Order")
    app.state.limiter = RateLimiter(get_settings().orders_per_hour)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins.split(","),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(erp.router)
    return app
