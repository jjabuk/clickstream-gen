"""CLI: write days as files. `python -m clickstream_gen --config clickstream.yaml`.

The settings file gives the range and the world; a flag in the command wins over the file.
"""

import argparse
from dataclasses import replace
from datetime import date
from pathlib import Path

from clickstream_gen.config import GeneratorConfig
from clickstream_gen.faults import Fault
from clickstream_gen.files import write_days
from clickstream_gen.settings import Settings, load_settings


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write simulated shop days as JSONL files.")
    parser.add_argument(
        "--config", type=Path, help="YAML file: `from`, `to` and any GeneratorConfig field"
    )
    parser.add_argument("--date", type=date.fromisoformat, help="one day, UTC")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, help="first day, UTC")
    parser.add_argument("--to", dest="last", type=date.fromisoformat, help="last day, included")
    parser.add_argument("--out", type=Path, default=Path("data"), help="output directory")
    parser.add_argument("--seed", type=int, help=f"default {GeneratorConfig.seed}")
    parser.add_argument(
        "--fault",
        type=Fault,
        choices=list(Fault),
        help="break the event file of the day (one day only), to exercise write-audit-publish",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_settings(args.config) if args.config else Settings(GeneratorConfig())
        config = settings.config if args.seed is None else replace(settings.config, seed=args.seed)
    except (OSError, ValueError) as e:
        parser.error(str(e))

    if args.date and (args.first or args.last):
        parser.error("--date excludes --from and --to")
    first = args.date or args.first or settings.first
    last = args.date or args.last or settings.last
    if first is None or last is None:
        parser.error("give --date, or --from and --to, in the command or in the --config file")
    if args.fault and first != last:
        parser.error("--fault needs a single day")

    faults = {first: args.fault} if args.fault else None
    for d in write_days(config, first, last, args.out, faults):
        print(
            f"{d.day}: {d.events} events, {d.orders} new orders, "
            f"{d.status_changes} order status changes"
        )
    print(f"-> {args.out}/")


if __name__ == "__main__":
    main()
