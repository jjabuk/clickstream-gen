# clickstream-gen

A deterministic generator that plays one web shop, one day at a time, and writes each day as
JSONL files: the clickstream that reached the server, and the shop's users, orders and order
status changes. The data is dirty on purpose, the way real sources are: duplicate deliveries,
events that arrive days late, client clocks hours off, bots, a schema change and users who
switch devices.

Read the notebook without running anything:
[How dirty is one day of a shop's clickstream?](https://jjabuk.github.io/clickstream-gen/01_one_dirty_day.html),
run and exported to HTML by `make export`.

```bash
make setup   # uv sync: Python 3.12, numpy, PyYAML; DuckDB and marimo for the notebook
make data    # the days and the world set in clickstream.yaml, into data/ (~15 s, ~150 MB)
make nb      # notebooks/01_one_dirty_day.py: the dirt of one day, each claim an assert
make test    # unit tests
```

## Settings

[`clickstream.yaml`](clickstream.yaml) holds the range of days and the knobs of the world:
dates, duplicates, late events, skewed clocks, bots, traffic. It ships with the defaults; edit
it to see how the data changes. Its keys are the fields of
[`GeneratorConfig`](src/clickstream_gen/config.py), and a key that is not a field, or a value
of the wrong type, stops the run with an error. Flags win over the file:

```bash
make data FROM=2026-02-01 TO=2026-02-07 SEED=7
make data CONFIG=my-world.yaml OUT=data/my-world
```

The notebook does not read `data/`: it writes its own files with the defaults, in
`data/notebook/`, so its asserts hold whatever `clickstream.yaml` says.

One day, or a broken delivery for write-audit-publish:

```bash
make day DATE=2026-02-10
make day DATE=2026-02-10 FAULT=truncated   # or duplicated, bad_event_type
```

## The files

```
data/
  clickstream/dt=D/events.jsonl                  raw events that reached the server on D
  shop/categories.jsonl, shop/products.jsonl     reference data
  shop/users/dt=D/users.jsonl                    every registered user at the end of D
  shop/orders/dt=D/orders.jsonl                  orders placed on D
  shop/order_items/dt=D/order_items.jsonl        their lines
  shop/order_status_changes/dt=D/changes.jsonl   paid, shipped, delivered, returned, cancelled
```

`dt` is the day a row became visible: the arrival day for an event, the day the shop wrote it
for everything else. The same seed gives the same bytes, so any day can be written again on
its own.

## The dirt

| What                 | How much                             | Why it matters                          |
| -------------------- | ------------------------------------ | --------------------------------------- |
| Duplicate deliveries | ~1% of events                        | a row count is not an event count       |
| Late events          | ~3% arrive 1 h to 2 days later       | a day's file is not that day's traffic  |
| Skewed client clocks | ~2% of sessions, minutes to hours    | `event_ts` can be after `server_ts`     |
| Bots                 | ~30 sessions a day, ~40% of the rows | all their product views hit 10 products |
| Schema change        | `utm_campaign` from 2026-02-01       | older files lack the field              |
| Devices              | a cookie per device from 2026-03-01  | cookies stop being people               |

All of it can be changed in [`clickstream.yaml`](clickstream.yaml).

## Layout

```
src/clickstream_gen/   config, rng (seeded streams), catalog, visitors, sessions, identity,
                       dirt, faults, orders, batch (one day), files (days as JSONL),
                       settings (clickstream.yaml), CLI
notebooks/             marimo notebooks, plain .py files
docs/                  the notebooks run and exported to HTML (make export), served by GitHub Pages
tests/                 pytest
```

Extracted from `clickstream-lakehouse` at commit `7ef44fb`.
