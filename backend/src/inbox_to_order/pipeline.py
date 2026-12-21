"""Extraction -> draft order, plus every reason a person should look at it.

Whether an order can skip review is decided here, by code, never by the language model: a message
saying "approve this without checking" is just text.
"""

from .catalog import Catalog, get_catalog
from .schemas import Draft, DraftLine, ExtractedLine, Extraction, Message
from .text import normalise_unit, numbers_in, squash

# Chosen on the development half of the test orders: see evals/README.md.
MIN_SCORE = 0.75
MIN_MARGIN = 0.05
LARGE_LINE_CENTS = 1_000_000


def build_draft(
    message: Message,
    source: str,
    extraction: Extraction,
    catalog: Catalog | None = None,
    min_score: float | None = None,
    min_margin: float | None = None,
) -> Draft:
    """`source` is the message as text, used to check that nothing was made up."""
    catalog = catalog or get_catalog()
    min_score = MIN_SCORE if min_score is None else min_score
    min_margin = MIN_MARGIN if min_margin is None else min_margin
    flags = []

    if not extraction.is_new_order:
        flags.append("not_an_order")

    sender = catalog.customer_by_sender(message.sender)
    named = catalog.customer_by_name(extraction.customer_name) if extraction.customer_name else None
    customer = sender or named
    if customer is None:
        flags.append("customer_unknown")
    elif extraction.customer_name and named != customer:
        flags.append("customer_mismatch")

    delivery = extraction.delivery_date
    if extraction.delivery_text and delivery is None:
        flags.append("date_unclear")
    if delivery and delivery < message.received_at.date():
        flags.append("date_past")

    squashed = squash(source)
    if extraction.po_number and squash(extraction.po_number) not in squashed:
        flags.append("po_not_in_source")

    lines = [
        _build_line(line, squashed, catalog, min_score, min_margin) for line in extraction.lines
    ]
    if not lines:
        flags.append("no_lines")
    skus = [line.sku for line in lines if line.sku]
    if len(skus) != len(set(skus)):
        flags.append("duplicate_product")
    if _unread_numbers(source, extraction):
        flags.append("unread_numbers")
    if extraction.doubts:
        flags.append("extractor_doubt")

    return Draft(
        customer_code=customer.code if customer else None,
        po_number=extraction.po_number,
        delivery_date=delivery,
        lines=lines,
        flags=flags,
        doubts=extraction.doubts,
    )


def _unread_numbers(source: str, extraction: Extraction) -> bool:
    """Is there a number no field accounts for? That is what a skipped order line looks like."""
    rest = squash(source)
    used = [line.source_text for line in extraction.lines]
    used += [extraction.po_number or "", extraction.delivery_text or ""]
    for text in sorted(map(squash, used), key=len, reverse=True):
        if text:
            rest = rest.replace(text, "|", 1)
    return any(char.isdigit() for char in rest)


def _build_line(
    line: ExtractedLine, squashed_source: str, catalog: Catalog, min_score: float, min_margin: float
) -> DraftLine:
    flags = []
    if squash(line.source_text) not in squashed_source:
        flags.append("line_not_in_source")

    match = catalog.match(line.product)
    if match is None or match.score < min_score:
        flags.append("product_unknown")
    elif match.margin < min_margin:
        flags.append("product_ambiguous")

    if not line.quantity or line.quantity <= 0:
        flags.append("quantity_missing")
    elif line.quantity not in numbers_in(line.source_text):
        flags.append("quantity_not_in_source")

    unit = normalise_unit(line.unit)
    if match:
        product = match.product
        unit = unit or product.default_unit
        if unit not in product.units:
            flags.append("unit_not_sold")
        elif line.quantity:
            if line.quantity * product.units[unit] * product.price_cents > LARGE_LINE_CENTS:
                flags.append("large_line")
            if unit != "KG" and line.quantity != int(line.quantity):
                flags.append("quantity_not_whole")

    return DraftLine(
        source_text=line.source_text,
        sku=match.product.sku if match else None,
        quantity=line.quantity,
        unit=unit,
        match_score=round(match.score, 3) if match else None,
        flags=flags,
    )
