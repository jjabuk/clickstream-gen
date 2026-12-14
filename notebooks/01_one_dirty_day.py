import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell(hide_code=True)
def _():
    import marimo as mo

    return (mo,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # How dirty is one day of a shop's clickstream?

    *clickstream-gen, DuckDB*

    Where does a web shop's traffic come from, before anyone loads, cleans or models it? Here,
    from a generator that plays the shop one day at a time and writes each day as plain JSONL
    files, the way a source system would hand them over. It is
    deterministic: the same seed gives the same bytes, so every number below can be checked,
    and each claim is an `assert`.

    **What it shows**, on the events that reached the server on 2026-02-10:

    1. **Every day is a set of files.** Events per arrival day, and the shop's users, orders,
       order lines and order status changes per day they were written.
    2. **An event can arrive twice.** About 1% of rows repeat an `event_id`.
    3. **An event can arrive days late.** About 3% of the day's rows happened one or two days
       earlier, so the file of a day is not the traffic of that day.
    4. **A client clock can be hours off.** Some events claim to have happened after the server
       received them.
    5. **Much of the traffic is bots.** Rows without a cookie, some with a browser's user
       agent, and all their product views on ten products.
    6. **The schema changes.** `utm_campaign` does not exist before 2026-02-01.
    7. **People change devices.** From 2026-03-01 a logged-in user has a cookie per device.
    8. **Orders live on.** An order is written once and then changes status for days, in later
       files.

    *Run it yourself:* `make nb`. The first run writes the notebook's own files with the
    default settings, in `data/notebook/` (about 15 s), so the asserts hold whatever
    `clickstream.yaml` says.
    """)


@app.cell
def _(mo):
    from datetime import date

    import duckdb

    from clickstream_gen.config import GeneratorConfig
    from clickstream_gen.files import write_days

    # Its own files, with the default settings: `make data` may have written another world.
    DATA = mo.notebook_dir().parent / "data" / "notebook"
    FIRST, LAST = date(2026, 1, 25), date(2026, 3, 7)
    DAY = "2026-02-10"
    if not (DATA / "clickstream" / f"dt={LAST}").exists():
        write_days(GeneratorConfig(), FIRST, LAST, DATA)

    con = duckdb.connect()
    con.sql("SET TimeZone = 'UTC'")
    con.sql(f"""
        CREATE VIEW events AS
        SELECT * FROM read_json('{DATA}/clickstream/*/events.jsonl',
                                format = 'newline_delimited', union_by_name = true,
                                hive_partitioning = true)
    """)

    def rows(sql: str) -> list[dict]:
        """A query's result as a list of dicts, one per row: no dataframe library needed."""
        rel = con.sql(sql)
        return [dict(zip(rel.columns, row, strict=True)) for row in rel.fetchall()]

    def table(*results: list[dict]):
        """Show one or more query results as tables."""
        return mo.vstack([mo.ui.table(r, selection=None) for r in results])

    return DATA, DAY, rows, table


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 1. A day is a set of files

    One folder per table and per day, `dt=` naming the day. Events are filed by the day they
    reached the server, orders and users by the day the shop wrote them. Reference data,
    categories and products, does not change and is one file each.
    """)


@app.cell
def _(DATA, DAY, table):
    files = sorted(p for p in DATA.rglob("*.jsonl") if f"dt={DAY}" in str(p) or "dt=" not in str(p))
    table(
        [
            {
                "file": str(p.relative_to(DATA)),
                "lines": sum(1 for _ in p.open()),
                "KB": p.stat().st_size // 1024,
            }
            for p in files
        ]
    )
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2–5. The dirt in one day of events

    One row per delivery of an event. `event_ts` comes from the visitor's device, `server_ts`
    is when the shop received it.
    """)


@app.cell
def _(DAY, rows, table):
    dirt = rows(f"""
        SELECT
            count(*)                                                     AS rows,
            count(DISTINCT event_id)                                     AS events,
            count(*) - count(DISTINCT event_id)                          AS duplicate_rows,
            count(*) FILTER (WHERE CAST(event_ts AS DATE) < dt)          AS from_earlier_days,
            count(*) FILTER (WHERE event_ts > server_ts + INTERVAL 1 MINUTE) AS from_the_future,
            count(*) FILTER (WHERE cookie_id IS NULL)                    AS without_cookie
        FROM events WHERE dt = DATE '{DAY}'
    """)
    d = dirt[0]
    assert 0.005 < d["duplicate_rows"] / d["rows"] < 0.02
    assert 0.02 < d["from_earlier_days"] / d["rows"] < 0.05
    assert d["from_the_future"] > 0
    assert 0.3 < d["without_cookie"] / d["rows"] < 0.5
    table(dirt)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    **Duplicates.** The same event, delivered twice: same `event_id`, a later `server_ts`.
    Most retries come seconds later, some hours later. A count of rows is not a count of
    events.
    """)


@app.cell
def _(DAY, rows, table):
    table(
        rows(f"""
        SELECT event_id, event_type, event_ts, server_ts
        FROM events
        WHERE dt = DATE '{DAY}'
          AND event_id IN (SELECT event_id FROM events WHERE dt = DATE '{DAY}'
                           GROUP BY event_id HAVING count(*) > 1)
        ORDER BY event_id, server_ts
        LIMIT 6
    """)
    )
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    **Late events.** Rows by how many days before the file's day they happened. A daily
    report that counts only the file of its day misses the events still on their way, and
    the file of a day changes the totals of earlier days.
    """)


@app.cell
def _(DAY, rows, table):
    late = rows(f"""
        SELECT dt - CAST(event_ts AS DATE) AS days_before_arrival, count(*) AS rows
        FROM events WHERE dt = DATE '{DAY}'
        GROUP BY ALL ORDER BY 1
    """)
    assert {r["days_before_arrival"] for r in late} == {0, 1, 2}
    table(late)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    **Bots.** Rows without a cookie are bots: crawlers that say so, scripts, and some that
    pretend to be a browser. All their product views go to ten products, and there are more
    of them than all the product views of people. A product ranking built on raw views is a
    ranking of what bots like.
    """)


@app.cell
def _(DAY, rows, table):
    bots = rows(f"""
        SELECT user_agent, count(*) AS rows
        FROM events WHERE dt = DATE '{DAY}' AND cookie_id IS NULL
        GROUP BY ALL ORDER BY rows DESC
    """)
    product_views = rows(f"""
        SELECT cookie_id IS NULL AS bot, count(DISTINCT product_id) AS products,
               count(*) AS product_views
        FROM events WHERE dt = DATE '{DAY}' AND product_id IS NOT NULL
        GROUP BY ALL ORDER BY ALL
    """)
    people, robots = product_views
    assert any(r["user_agent"].startswith("Mozilla") for r in bots)
    assert robots["products"] == 10 and robots["product_views"] > people["product_views"]
    table(bots, product_views)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 6. The schema changes

    From 2026-02-01 the shop's client sends `utm_campaign`, the marketing campaign a visit
    came from. Older files do not have the field at all. Reading all files together needs
    `union_by_name`, and the column is `NULL` before that day.
    """)


@app.cell
def _(rows, table):
    utm = rows("""
        SELECT dt, count(*) AS rows, count(utm_campaign) AS with_utm_campaign
        FROM events WHERE dt BETWEEN DATE '2026-01-30' AND DATE '2026-02-02'
        GROUP BY dt ORDER BY dt
    """)
    with_utm = [r["with_utm_campaign"] for r in utm]
    assert with_utm[:2] == [0, 0] and with_utm[2] > 0
    table(utm)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 7. People change devices

    Until 2026-03-01 a user has one cookie. From then on a user has one on the phone and one
    on the computer, and a few share a computer with someone else. Counting cookies stops
    being counting people.
    """)


@app.cell
def _(rows, table):
    devices = rows("""
        SELECT CAST(event_ts AS DATE) >= DATE '2026-03-01' AS from_march,
               count(DISTINCT user_id) AS users, count(DISTINCT cookie_id) AS cookies
        FROM events WHERE user_id IS NOT NULL
        GROUP BY ALL ORDER BY ALL
    """)
    before, after = devices
    assert before["cookies"] == before["users"] and after["cookies"] > after["users"]
    table(devices)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 8. An order lives on in later files

    An order is in the orders file of the day it was placed, and then its status changes,
    each in the file of the day it happened: paid, shipped, delivered, sometimes returned.
    The current state of an order is the last of them.
    """)


@app.cell
def _(DATA, DAY, rows, table):
    order = rows(f"""
        SELECT * FROM read_json('{DATA}/shop/orders/dt={DAY}/orders.jsonl') LIMIT 1
    """)
    order_id = order[0]["order_id"]
    life = rows(f"""
        SELECT dt, status, changed_at
        FROM read_json('{DATA}/shop/order_status_changes/*/changes.jsonl', hive_partitioning = true)
        WHERE order_id = {order_id} ORDER BY changed_at
    """)
    assert life[0]["status"] in ("paid", "cancelled") and len({r["dt"] for r in life}) > 1
    table(order, life)
    return


if __name__ == "__main__":
    app.run()
