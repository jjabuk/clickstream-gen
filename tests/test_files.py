import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from clickstream_gen.batch import build_batch, simulate_day, to_jsonl
from clickstream_gen.catalog import build_catalog
from clickstream_gen.config import GeneratorConfig
from clickstream_gen.faults import Fault, apply_fault
from clickstream_gen.files import write_days
from clickstream_gen.orders import timeline
from clickstream_gen.visitors import build_visitor_pool

CONFIG = GeneratorConfig(
    seed=5,
    n_visitors=300,
    sessions_per_day=250,
    bot_sessions_per_day=6,
    late_rate=0.2,
    duplicate_rate=0.1,
)
FIRST, LAST = date(2026, 1, 20), date(2026, 1, 26)


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def part(day: date) -> str:
    return f"dt={day.isoformat()}"


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("data")
    write_days(CONFIG, FIRST, LAST, path)
    return path


def test_events_equal_the_batch_built_on_its_own(out: Path) -> None:
    catalog, pool = build_catalog(CONFIG), build_visitor_pool(CONFIG)
    for day in (FIRST, LAST):
        written = (out / "clickstream" / part(day) / "events.jsonl").read_bytes()
        assert written == to_jsonl(build_batch(CONFIG, catalog, pool, day))


def test_every_file_of_every_day_exists(out: Path) -> None:
    for n in range((LAST - FIRST).days + 1):
        p = part(FIRST + timedelta(days=n))
        for name in (
            f"clickstream/{p}/events.jsonl",
            f"shop/users/{p}/users.jsonl",
            f"shop/orders/{p}/orders.jsonl",
            f"shop/order_items/{p}/order_items.jsonl",
            f"shop/order_status_changes/{p}/changes.jsonl",
        ):
            assert (out / name).is_file(), name
    assert read(out / "shop" / "categories.jsonl")
    assert len(read(out / "shop" / "products.jsonl")) == CONFIG.n_products


def test_orders_are_written_on_the_day_of_their_session(out: Path) -> None:
    catalog, pool = build_catalog(CONFIG), build_visitor_pool(CONFIG)
    sim = simulate_day(CONFIG, catalog, pool, FIRST)
    orders = read(out / "shop" / "orders" / part(FIRST) / "orders.jsonl")
    assert [o["order_id"] for o in orders] == [o.order_id for o in sim.orders]
    items = read(out / "shop" / "order_items" / part(FIRST) / "order_items.jsonl")
    assert len(items) == sum(len(o.items) for o in sim.orders)


def test_status_changes_land_on_the_day_the_shop_made_them(out: Path) -> None:
    """Every step of an order placed in the range is written once, on max(order day, step day)."""
    catalog, pool = build_catalog(CONFIG), build_visitor_pool(CONFIG)
    expected: dict[str, set[tuple[int, str]]] = {}
    for n in range((LAST - FIRST).days + 1):
        day = FIRST + timedelta(days=n)
        for o in simulate_day(CONFIG, catalog, pool, day).orders:
            for status, ts in timeline(CONFIG, o.order_id, o.created_at)[1:]:
                landed = max(day, ts.date())
                if landed <= LAST:
                    expected.setdefault(part(landed), set()).add((o.order_id, status))
    for p, steps in expected.items():
        changes = read(out / "shop" / "order_status_changes" / p / "changes.jsonl")
        assert steps <= {(c["order_id"], c["status"]) for c in changes}


def test_status_changes_are_chronological(out: Path) -> None:
    changes = read(out / "shop" / "order_status_changes" / part(LAST) / "changes.jsonl")
    assert changes, "orders placed before the range still change status inside it"
    times = [datetime.fromisoformat(c["changed_at"]) for c in changes]
    assert times == sorted(times)


def test_users_hold_every_registered_user(out: Path) -> None:
    pool = build_visitor_pool(CONFIG)
    users = read(out / "shop" / "users" / part(LAST) / "users.jsonl")
    assert len(users) == sum(v.user_id is not None for v in pool.visitors)


def test_writing_again_gives_the_same_bytes(out: Path, tmp_path: Path) -> None:
    write_days(CONFIG, LAST, LAST, tmp_path)
    for f in tmp_path.rglob("*.jsonl"):
        assert f.read_bytes() == (out / f.relative_to(tmp_path)).read_bytes(), f


def test_a_fault_breaks_only_the_event_file(out: Path, tmp_path: Path) -> None:
    write_days(CONFIG, LAST, LAST, tmp_path, faults={LAST: Fault.TRUNCATED})
    catalog, pool = build_catalog(CONFIG), build_visitor_pool(CONFIG)
    broken = apply_fault(build_batch(CONFIG, catalog, pool, LAST), Fault.TRUNCATED)
    assert (tmp_path / "clickstream" / part(LAST) / "events.jsonl").read_bytes() == to_jsonl(broken)
    orders = f"shop/orders/{part(LAST)}/orders.jsonl"
    assert (tmp_path / orders).read_bytes() == (out / orders).read_bytes()


def test_the_range_must_be_in_order_and_inside_the_world(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_days(CONFIG, LAST, FIRST, tmp_path)
    with pytest.raises(ValueError):
        write_days(CONFIG, CONFIG.epoch - timedelta(days=1), FIRST, tmp_path)
