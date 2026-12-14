"""Write simulated days as files, the form in which a consumer of the generator receives them.

Layout under `out`:

    shop/categories.jsonl, shop/products.jsonl      reference data, the same every day
    clickstream/dt=D/events.jsonl                   raw events that reached the server on D
    shop/users/dt=D/users.jsonl                     every registered user as of the end of D
    shop/orders/dt=D/orders.jsonl                   orders created on D
    shop/order_items/dt=D/order_items.jsonl         their lines
    shop/order_status_changes/dt=D/changes.jsonl    status steps the shop made on D

`dt` is the day a row became visible: the arrival day for an event, the day the shop wrote it
for an order or a status change. Every file of a day is written, empty or not, and writing a
day again gives the same bytes.

The orders and their status changes are the ones a shop database would hold if the generator
had run once a day: an order is written on the day of the session that placed it, and a status
step on the later of that day and the day it happened.
"""

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from clickstream_gen.batch import DaySimulation, build_batch, lookback_days, simulate_day, to_jsonl
from clickstream_gen.catalog import Catalog, build_catalog
from clickstream_gen.config import GeneratorConfig
from clickstream_gen.faults import Fault, apply_fault
from clickstream_gen.orders import MAX_LIFECYCLE_DAYS, timeline
from clickstream_gen.visitors import VisitorPool, build_visitor_pool

Row = dict[str, object]


@dataclass(frozen=True)
class DayFiles:
    day: date
    events: int
    orders: int
    status_changes: int


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _days(first: date, last: date) -> Iterator[date]:
    for n in range((last - first).days + 1):
        yield first + timedelta(days=n)


def _write(path: Path, rows: list[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(to_jsonl(rows))


def categories(catalog: Catalog) -> list[Row]:
    return [{"category_id": c.category_id, "slug": c.slug} for c in catalog.categories]


def products(catalog: Catalog) -> list[Row]:
    return [
        {"product_id": p.product_id, "category_id": p.category_id, "price_cents": p.price_cents}
        for p in catalog.products
    ]


def users_on(config: GeneratorConfig, pool: VisitorPool, day: date) -> list[Row]:
    """Every registered user as the shop's `users` table holds it at the end of `day`.

    `updated_at` is the effective time of the latest attribute change, so it moves only when
    country or plan does.
    """
    rows: list[Row] = []
    for v in pool.visitors:
        if v.user_id is None:
            continue
        attrs = v.attributes_on(day)
        effective = [c.effective for c in v.changes if c.effective <= day]
        rows.append(
            {
                "user_id": v.user_id,
                "country": attrs["country"],
                "plan": attrs["plan"],
                "created_at": _midnight(config.epoch),
                "updated_at": _midnight(max(effective) if effective else config.epoch),
            }
        )
    return rows


def write_days(
    config: GeneratorConfig,
    first: date,
    last: date,
    out: Path,
    faults: Mapping[date, Fault] | None = None,
) -> list[DayFiles]:
    """Write the files of every day from `first` to `last`, both included.

    `faults` breaks the event file of the days it names (see `faults.py`); orders and users are
    never broken.
    """
    if first > last:
        raise ValueError("first must not be after last")
    if first < config.epoch:
        raise ValueError(f"{first} is before the start of the simulated world ({config.epoch})")
    faults = faults or {}
    catalog = build_catalog(config)
    pool = build_visitor_pool(config)
    _write(out / "shop" / "categories.jsonl", categories(catalog))
    _write(out / "shop" / "products.jsonl", products(catalog))

    # Each traffic day is simulated once. Its events can arrive up to `lookback_days` later, so
    # only that many days are kept; orders are small and their status steps come weeks later.
    keep = lookback_days(config)
    window: dict[date, DaySimulation] = {}
    steps_by_day: dict[date, list[Row]] = defaultdict(list)

    def simulate(day: date) -> DaySimulation:
        return window.get(day) or simulate_day(config, catalog, pool, day)

    report: list[DayFiles] = []
    for day in _days(max(config.epoch, first - timedelta(days=MAX_LIFECYCLE_DAYS)), last):
        sim = simulate_day(config, catalog, pool, day)
        window[day] = sim
        window.pop(day - timedelta(days=keep + 1), None)
        for order in sim.orders:
            for status, ts in timeline(config, order.order_id, order.created_at)[1:]:
                steps_by_day[max(day, ts.date())].append(
                    {"order_id": order.order_id, "status": status, "changed_at": ts}
                )
        if day < first:
            continue

        events = apply_fault(
            build_batch(config, catalog, pool, day, simulate=simulate), faults.get(day)
        )
        steps = sorted(steps_by_day.pop(day, []), key=lambda r: (r["changed_at"], r["order_id"]))
        part = f"dt={day.isoformat()}"
        _write(out / "clickstream" / part / "events.jsonl", events)
        _write(out / "shop" / "users" / part / "users.jsonl", users_on(config, pool, day))
        _write(
            out / "shop" / "orders" / part / "orders.jsonl",
            [
                {
                    "order_id": o.order_id,
                    "user_id": o.user_id,
                    "cookie_id": o.cookie_id,
                    "total_cents": o.total_cents,
                    "created_at": o.created_at,
                }
                for o in sim.orders
            ],
        )
        _write(
            out / "shop" / "order_items" / part / "order_items.jsonl",
            [
                {
                    "order_id": o.order_id,
                    "line_no": n,
                    "product_id": pid,
                    "quantity": qty,
                    "unit_price_cents": price,
                }
                for o in sim.orders
                for n, (pid, qty, price) in enumerate(o.items, start=1)
            ],
        )
        _write(out / "shop" / "order_status_changes" / part / "changes.jsonl", steps)
        report.append(DayFiles(day, len(events), len(sim.orders), len(steps)))
    return report
