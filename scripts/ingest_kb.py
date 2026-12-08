#!/usr/bin/env python3
"""Bulk-load map markers and wiki notes into the Leonida knowledge base.

Usage:
    python scripts/ingest_kb.py PATH [PATH ...] [--source NAME] [--bounds X0,Y0,X1,Y1]
    python scripts/ingest_kb.py --stats
    python scripts/ingest_kb.py --reseed

PATH can be a JSON, GeoJSON or CSV marker export, a Markdown file, or a folder
that holds any mix of those. The same files can also be dropped onto the
Tracker screen in the browser.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import get_settings  # noqa: E402
from backend.kb import importer  # noqa: E402
from backend.kb.seed import open_kb, seed  # noqa: E402


def _bounds(text: str) -> tuple[float, float, float, float]:
    parts = [float(p) for p in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bounds needs four numbers: X0,Y0,X1,Y1")
    return parts[0], parts[1], parts[2], parts[3]


def _print_stats(kb) -> None:
    stats = kb.stats()
    counts = stats.get("counts", {})
    print(f"Tracked pickups: {stats.get('found', 0)} found of {stats.get('total', 0)} ({stats.get('percent', 0)}%)")
    regions: dict[str, list[int]] = {}
    for row in stats.get("by_region", []):
        entry = regions.setdefault(row.get("region") or "Unsorted", [0, 0])
        entry[0] += row.get("found", 0)
        entry[1] += row.get("total", 0)
    for name, (found, total) in regions.items():
        print(f"  {name:28} {found:>4} / {total}")
    print(
        f"Places: {counts.get('items', 0)}  Missions: {counts.get('missions', 0)}  "
        f"Notes: {counts.get('docs', 0)}  Zones: {counts.get('zones', 0)}"
    )
    if counts.get("sample_items"):
        print(f"{counts['sample_items']} places are starter samples with unverified positions.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import markers and notes into the Leonida knowledge base.")
    parser.add_argument("paths", nargs="*", type=Path, help="files or folders to import")
    parser.add_argument("--source", help="label stored with every imported row (defaults to the file name)")
    parser.add_argument(
        "--bounds",
        type=_bounds,
        help="X0,Y0,X1,Y1 of the source map, to rescale its coordinates onto the app's 0 to 10000 grid",
    )
    parser.add_argument("--db", type=Path, help="knowledge base file (defaults to data/leonida.db)")
    parser.add_argument("--stats", action="store_true", help="print totals and exit")
    parser.add_argument("--reseed", action="store_true", help="reload the starter sample data")
    args = parser.parse_args(argv)

    settings = get_settings()
    settings.ensure_dirs()
    kb = open_kb(args.db or settings.db_path)
    try:
        if args.reseed:
            print("Starter data reloaded:", seed(kb, force=True))
        if not args.paths:
            if not (args.stats or args.reseed):
                parser.print_help()
                return 2
            _print_stats(kb)
            return 0
        failed = False
        for path in args.paths:
            if not path.exists():
                print(f"Not found: {path}", file=sys.stderr)
                failed = True
                continue
            kwargs = {"bounds": args.bounds} if args.bounds else {}
            report = importer.import_path(kb, path, args.source, **kwargs).as_dict()
            print(
                f"{path}: {report['items']} places, {report['missions']} missions, "
                f"{report['docs']} notes, {report['zones']} zones, {report['skipped']} skipped"
            )
            for warning in report["warnings"][:10]:
                print(f"  note: {warning}")
        kb.rebuild_index()
        _print_stats(kb)
        return 1 if failed else 0
    finally:
        kb.close()


if __name__ == "__main__":
    raise SystemExit(main())
