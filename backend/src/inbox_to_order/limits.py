"""What keeps a public demo free and fair: a daily AI allowance, a limit per address, a clean-up."""

import time
from collections import deque
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from threading import Lock

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .db import AIUsage, Correction, ErpOrder, ExtractionRun, Job, Order, OrderLine

# More than any one call can use: 20,000 characters in and 3,000 tokens out is about 180.
RESERVED = 200.0


def reserve_neurons(session: Session, daily_limit: float) -> bool:
    """Sets aside a call's worst case before making it, so that neither a crash halfway nor two
    workers at once can pass the limit. `settle_neurons` gives back what wasn't used."""
    if daily_limit < RESERVED:
        return False
    row = insert(AIUsage).values(day=datetime.now(UTC).date(), neurons=RESERVED)
    reserved = session.scalar(
        row.on_conflict_do_update(
            index_elements=[AIUsage.day],
            set_={"neurons": AIUsage.neurons + RESERVED},
            where=AIUsage.neurons + RESERVED <= daily_limit,
        ).returning(AIUsage.day)
    )
    session.commit()
    return reserved is not None


def settle_neurons(session: Session, used: float) -> None:
    today = session.get(AIUsage, datetime.now(UTC).date(), with_for_update=True)
    if today:  # just after midnight UTC there may be nothing to give back
        today.neurons = max(0.0, today.neurons + used - RESERVED)


class RateLimiter:
    """At most `limit` per address in any hour. Kept in memory: the API is a single process."""

    def __init__(self, limit: int, window: float = 3600):
        self.limit, self.window = limit, window
        self.seen: dict[str, deque[float]] = {}
        self.lock = Lock()

    def allow(self, address: str) -> bool:
        now = time.monotonic()
        with self.lock:
            for key in [k for k, times in self.seen.items() if times[-1] <= now - self.window]:
                del self.seen[key]
            times = self.seen.setdefault(group(address), deque())
            while times and times[0] <= now - self.window:
                times.popleft()
            if len(times) >= self.limit:
                return False
            times.append(now)
            return True


def group(address: str) -> str:
    """One home or phone usually holds a whole IPv6 /64, so those count as one address."""
    try:
        if ip_address(address).version == 6:
            return str(ip_network(f"{address}/64", strict=False))
    except ValueError:
        pass
    return address


def delete_old_orders(session: Session, keep: timedelta) -> int:
    old = list(
        session.scalars(select(Order.id).where(Order.received_at < datetime.now(UTC) - keep))
    )
    if old:
        for table in (OrderLine, Correction, ExtractionRun, Job):
            session.execute(delete(table).where(table.order_id.in_(old)))
        keys = [erp_key(order_id) for order_id in old]
        session.execute(delete(ErpOrder).where(ErpOrder.idempotency_key.in_(keys)))
        session.execute(delete(Order).where(Order.id.in_(old)))
    session.commit()
    return len(old)


def erp_key(order_id: int) -> str:
    return f"inbox-to-order-{order_id}"
