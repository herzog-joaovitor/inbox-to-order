"""Two ways to read a message: hand-written rules, and an open model on Cloudflare Workers AI."""

import io
import re
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

import httpx2 as httpx
from pydantic import ValidationError
from pypdf import PdfReader

from .catalog import get_catalog
from .config import Settings, get_settings
from .prompt import FORMAT, SYSTEM
from .schemas import ExtractedLine, Extraction, Message
from .text import NUMBER_WORDS, UNIT_BY_ALIAS, fold, parse_number

WEEKDAYS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")


@dataclass
class Usage:
    model: str = "rules"
    input_tokens: int = 0
    output_tokens: int = 0
    neurons: float = 0.0
    seconds: float = 0.0


class ExtractionFailed(Exception):
    """The model gave no usable answer. `usage` is what the attempt used, when it's known."""

    def __init__(self, reason: str, usage: Usage | None = None):
        super().__init__(reason)
        self.usage = usage


@dataclass
class Result:
    extraction: Extraction
    usage: Usage


class Extractor(Protocol):
    def extract(self, message: Message, source: str) -> Result: ...


def pdf_text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def pdf_page_count(pdf: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf)).pages)


def source_text(message: Message) -> str:
    """Everything the customer wrote, as text. A scanned PDF gives none, so it goes to review."""
    return "\n".join(filter(None, [message.text, pdf_text(message.pdf) if message.pdf else ""]))


# --- Rules -----------------------------------------------------------------------------------

_UNITS = "|".join(sorted(UNIT_BY_ALIAS, key=len, reverse=True))
_WORDS = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
_QTY = rf"(?P<qty>\d+(?:[.,]\d+)*|{_WORDS})"
_QTY_FIRST = re.compile(
    rf"^{_QTY}\s*(?:x\s+)?(?:(?P<unit>{_UNITS})\b\.?)?\s*(?:de\s+)?(?P<product>.+)$"
)
_QTY_LAST = re.compile(rf"^(?P<product>.+?)[\s:|=x-]+{_QTY}[\s|]*(?P<unit>{_UNITS})?\.?$")
_PO = re.compile(
    r"\b(?:pedido(?: de compra)?|ordem de compra|oc|po)\s*(?:n[o.º°]*\s*)?[:#]?\s*(\d[\w/-]*)"
)
_AND = re.compile(rf"\s+e\s+(?=(?:{_QTY.replace('?P<qty>', '?:')})\s)", re.IGNORECASE)
_GREETING = re.compile(
    r"^.*?\b(?:preciso de|me manda|separa pra mim|manda|quero)\s+", re.IGNORECASE
)
_DELIVERY = re.compile(
    rf"\b(hoje|amanha|\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?|(?:{'|'.join(WEEKDAYS)})(?:-feira)?)\b"
)


class RulesExtractor:
    """The baseline: free and instant, but it only understands tidy lists."""

    def extract(self, message: Message, source: str) -> Result:
        started = time.perf_counter()
        lines = []
        for row in re.split(r"\n|;|,(?!\d)|[.!?](?:\s|$)", _AND.sub("\n", source)):
            row = _GREETING.sub("", row)
            if line := self._line(row.strip(" \t-*•.")):
                lines.append(line)
        folded = fold(source)
        # Row by row, so "segue pedido" above "12 cx leite" isn't read as order number 12.
        po = next(filter(None, (_PO.search(fold(row)) for row in source.splitlines())), None)
        delivery = _DELIVERY.search(folded)
        extraction = Extraction(
            is_new_order=bool(lines),
            customer_name=next(
                (c.name for c in get_catalog().customers if fold(c.name) in folded), None
            ),
            po_number=po.group(1).upper() if po else None,
            delivery_text=delivery.group(1) if delivery else None,
            delivery_date=(
                parse_day(delivery.group(1), message.received_at.date()) if delivery else None
            ),
            lines=lines,
            doubts=[],
        )
        return Result(extraction, Usage(seconds=time.perf_counter() - started))

    def _line(self, row: str) -> ExtractedLine | None:
        folded = fold(row)
        if _PO.search(folded):
            return None
        found = _QTY_FIRST.match(folded) or _QTY_LAST.match(folded)
        if not found or not re.search(r"[a-z]{3}", found["product"]):
            return None
        quantity = found["qty"]
        return ExtractedLine(
            source_text=row,
            product=found["product"],
            quantity=NUMBER_WORDS.get(quantity) or parse_number(quantity),
            unit=found["unit"],
        )


def parse_day(text: str, today: date) -> date | None:
    """'amanha', 'sexta' or '12/01' -> the next such day."""
    if text == "hoje":
        return today
    if text == "amanha":
        return today + timedelta(days=1)
    weekday = text.removesuffix("-feira")
    if weekday in WEEKDAYS:
        return today + timedelta(days=(WEEKDAYS.index(weekday) - today.weekday() - 1) % 7 + 1)
    try:
        day, month, *rest = (int(part) for part in text.split("/"))
        if rest:
            return date(rest[0] + (2000 if rest[0] < 100 else 0), month, day)
        this_year = date(today.year, month, day)
        # '05/01' written in December means next January; '10/12' on the 11th is just late.
        return this_year if (today - this_year).days < 180 else date(today.year + 1, month, day)
    except ValueError:
        return None


# --- AI --------------------------------------------------------------------------------------

MAX_OUTPUT_TOKENS = 3_000


class AIExtractor:
    """An open model, called over HTTP. PDFs reach it as text, so a scanned one goes to a person."""

    def __init__(self, settings: Settings | None = None, client: httpx.Client | None = None):
        self.settings = settings or get_settings()
        if not self.settings.cloudflare_account_id:
            raise RuntimeError("Set ITO_CLOUDFLARE_ACCOUNT_ID and ITO_CLOUDFLARE_API_TOKEN")
        self.client = client or httpx.Client(timeout=60)

    def extract(self, message: Message, source: str) -> Result:
        started = time.perf_counter()
        weekday = WEEKDAYS[message.received_at.weekday()]
        prompt = (
            f"Received: {message.received_at:%Y-%m-%d} ({weekday})\n<message>\n{source}\n</message>"
        )
        account = self.settings.cloudflare_account_id
        token = self.settings.cloudflare_api_token.get_secret_value()
        try:
            response = self.client.post(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "model": self.settings.ai_model,
                    "messages": [
                        {"role": "system", "content": SYSTEM + FORMAT},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0,
                    "max_tokens": MAX_OUTPUT_TOKENS,
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
            response.raise_for_status()
            body = response.json()
            answer = body["choices"][0]["message"]["content"] or ""
            used = body["usage"]
            usage = Usage(
                model=self.settings.ai_model,
                input_tokens=used["prompt_tokens"],
                output_tokens=used["completion_tokens"],
                neurons=used["neurons"],
                seconds=time.perf_counter() - started,
            )
        except httpx.HTTPStatusError as error:
            raise ExtractionFailed(
                f"HTTP {error.response.status_code}: {error.response.text[:200]}"
            ) from error
        except (httpx.HTTPError, ValueError, LookupError, TypeError) as error:
            raise ExtractionFailed(f"{type(error).__name__}: {error}"[:200]) from error
        try:
            # Some answers come wrapped in a code fence in spite of the prompt.
            extraction = Extraction.model_validate_json(
                answer[answer.find("{") : answer.rfind("}") + 1]
            )
        except ValidationError as error:
            raise ExtractionFailed("The answer didn't fit the schema", usage) from error
        return Result(extraction, usage)


def get_extractor(name: str, settings: Settings | None = None) -> Extractor:
    return AIExtractor(settings) if name == "ai" else RulesExtractor()
