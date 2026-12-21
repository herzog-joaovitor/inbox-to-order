"""The shapes that move through the pipeline: message -> extraction -> draft."""

from datetime import date, datetime

from pydantic import BaseModel, Field


class Message(BaseModel):
    sender: str
    received_at: datetime
    text: str = ""
    pdf: bytes | None = None


class ExtractedLine(BaseModel):
    source_text: str = Field(description="The words of the message this line comes from, verbatim.")
    product: str = Field(description="The product as the customer wrote it, without quantity.")
    quantity: float | None = Field(description="Null if the customer gave no clear quantity.")
    unit: str | None = Field(description="Unit as written (cx, fardo, kg...), null if none.")


class Extraction(BaseModel):
    """What the message says. No catalogue knowledge: matching happens later, in code."""

    is_new_order: bool = Field(description="False for questions, cancellations, complaints, etc.")
    customer_name: str | None
    po_number: str | None = Field(description="The customer's own order number, if given.")
    delivery_text: str | None = Field(description="The words asking for a delivery date, verbatim.")
    delivery_date: date | None = Field(description="Null if absent or not a single clear day.")
    lines: list[ExtractedLine]
    doubts: list[str] = Field(description="What a person should check. Empty if nothing.")


class DraftLine(BaseModel):
    source_text: str = ""
    sku: str | None = None
    quantity: float | None = None
    unit: str | None = None
    match_score: float | None = None
    flags: list[str] = []


class Draft(BaseModel):
    customer_code: str | None = None
    po_number: str | None = None
    delivery_date: date | None = None
    lines: list[DraftLine] = []
    flags: list[str] = []
    doubts: list[str] = []

    @property
    def needs_review(self) -> bool:
        return bool(self.flags or any(line.flags for line in self.lines))
