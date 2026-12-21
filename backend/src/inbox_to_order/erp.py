"""A stand-in for a company's ERP: strict about what it accepts, and safe to call twice."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .catalog import get_catalog
from .db import ErpOrder, get_session

router = APIRouter(prefix="/erp", tags=["mock ERP"])


class ErpLine(BaseModel):
    sku: str
    quantity: float = Field(gt=0)
    unit: str


class ErpOrderIn(BaseModel):
    customer_code: str
    po_number: str | None = None
    delivery_date: date | None = None
    lines: list[ErpLine] = Field(min_length=1)


@router.post("/orders", status_code=201)
def create_order(
    order: ErpOrderIn,
    idempotency_key: Annotated[str, Header()],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    catalog = get_catalog()
    if order.customer_code not in catalog.customer_by_code:
        raise HTTPException(422, "Unknown customer")
    for line in order.lines:
        product = catalog.by_sku.get(line.sku)
        if product is None or line.unit not in product.units:
            raise HTTPException(422, f"Invalid line: {line.sku} in {line.unit}")
    session.execute(
        insert(ErpOrder)
        .values(idempotency_key=idempotency_key, payload=order.model_dump(mode="json"))
        .on_conflict_do_nothing()
    )
    session.commit()
    number = session.scalar(select(ErpOrder.id).where(ErpOrder.idempotency_key == idempotency_key))
    return {"number": f"ERP-{number:06}"}
