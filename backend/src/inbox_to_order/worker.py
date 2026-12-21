"""Background jobs, queued in Postgres.

Workers claim jobs with FOR UPDATE SKIP LOCKED, so any number can run at once without a separate
message broker, and a job is queued in the same transaction as the change that caused it.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import anthropic
import httpx2 as httpx
from pypdf.errors import PyPdfError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import ExtractionRun, Job, Order, OrderLine, get_engine
from .extract import ExtractionFailed, Extractor, get_extractor, source_text
from .pipeline import build_draft
from .schemas import Message

log = logging.getLogger(__name__)
LOCAL = ZoneInfo("America/Sao_Paulo")  # "amanhã" means tomorrow for the customer, not in UTC
STUCK_AFTER = timedelta(minutes=10)  # longer than any extraction, retries included


def enqueue(session: Session, kind: str, order: Order) -> None:
    session.add(Job(kind=kind, order_id=order.id))


def claim(session: Session) -> Job | None:
    """The next due job, marked as running. Also picks up jobs whose worker died."""
    now = datetime.now(UTC)
    job = session.scalar(
        select(Job)
        .where(
            or_(
                (Job.status == "pending") & (Job.run_after <= func.now()),
                (Job.status == "running") & (Job.started_at < now - STUCK_AFTER),
            )
        )
        .order_by(Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job:
        job.status, job.started_at = "running", now
        job.attempts += 1
    session.commit()
    return job


def spent_today(session: Session) -> float:
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return session.scalar(
        select(func.coalesce(func.sum(ExtractionRun.cost_usd), 0.0)).where(
            ExtractionRun.created_at >= midnight
        )
    )


def extract_order(
    session: Session, order: Order, settings: Settings, extractor: Extractor | None = None
) -> None:
    if order.status != "received":
        return  # a retry of a job that had already finished
    message = Message(
        sender=order.sender,
        received_at=order.received_at.astimezone(LOCAL),
        text=order.body,
        pdf=order.pdf,
    )
    over_budget = (
        settings.extractor == "claude" and spent_today(session) >= settings.daily_budget_usd
    )
    extractor = extractor or get_extractor("rules" if over_budget else settings.extractor, settings)
    source = source_text(message)
    result = extractor.extract(message, source)
    draft = build_draft(message, source, result.extraction)
    if over_budget:
        draft.flags.append("over_budget")

    session.add(ExtractionRun(order_id=order.id, **vars(result.usage)))
    order.source = source
    order.customer_code = draft.customer_code
    order.po_number = draft.po_number
    order.delivery_date = draft.delivery_date
    order.flags = draft.flags
    order.doubts = draft.doubts
    order.lines = [OrderLine(position=i, **line.model_dump()) for i, line in enumerate(draft.lines)]
    if draft.needs_review or not settings.auto_approve:
        order.status = "needs_review"
    else:
        order.status, order.approved_by = "approved", "auto"
        enqueue(session, "export", order)


def export_order(
    session: Session, order: Order, settings: Settings, post: Callable = httpx.post
) -> None:
    if order.status != "approved":
        return
    response = post(
        settings.erp_url,
        json={
            "customer_code": order.customer_code,
            "po_number": order.po_number,
            "delivery_date": order.delivery_date.isoformat() if order.delivery_date else None,
            "lines": [
                {"sku": line.sku, "quantity": line.quantity, "unit": line.unit}
                for line in order.lines
            ],
        },
        # If the reply gets lost and the job runs again, the ERP returns the order it already has.
        headers={"Idempotency-Key": f"inbox-to-order-{order.id}"},
        timeout=15,
    )
    response.raise_for_status()
    order.erp_number = response.json()["number"]
    order.status = "exported"


HANDLERS = {"extract": extract_order, "export": export_order}
PERMANENT = (anthropic.BadRequestError, anthropic.AuthenticationError, PyPdfError)
EXPECTED = (ExtractionFailed, anthropic.AnthropicError, httpx.HTTPError, PyPdfError)


def run_one(session: Session, settings: Settings | None = None, **overrides) -> bool:
    """Runs one job. False if there was nothing to do."""
    settings = settings or get_settings()
    job = claim(session)
    if job is None:
        return False
    try:
        order = session.get_one(Order, job.order_id)
        HANDLERS[job.kind](session, order, settings, **overrides)
        job.status, job.error = "done", None
        session.commit()
    except Exception as error:
        session.rollback()
        if not isinstance(error, EXPECTED):
            log.exception("Unexpected error in job %s", job.id)
        job.error = f"{type(error).__name__}: {error}"[:500]
        if job.attempts < settings.job_max_attempts and not isinstance(error, PERMANENT):
            job.status = "pending"
            job.run_after = datetime.now(UTC) + timedelta(seconds=5 * 4 ** (job.attempts - 1))
        else:
            job.status = "failed"
            order = session.get_one(Order, job.order_id)
            order.status, order.error = "failed", f"{job.kind}_failed"
        session.commit()
        log.warning("Job %s (%s) %s: %s", job.id, job.kind, job.status, job.error)
    return True


def run_forever(poll_seconds: float = 1.0) -> None:
    log.info("Worker started (extractor: %s)", get_settings().extractor)
    while True:
        with Session(get_engine()) as session:
            busy = run_one(session)
        if not busy:
            time.sleep(poll_seconds)
