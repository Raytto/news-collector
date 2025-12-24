from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))

from backend import db  # noqa: E402

DEFAULT_DB = ROOT / "data" / "info.db"


def ensure_visibility(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    db._ensure_visibility_tables(conn)  # type: ignore[attr-defined]
    db.ensure_visibility_defaults(conn)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create visibility tables and seed defaults")
    parser.add_argument("--db", dest="db_path", default=str(DEFAULT_DB), help="Path to SQLite db (default: data/info.db)")
    args = parser.parse_args()
    path = Path(args.db_path)
    if not path.exists():
        raise SystemExit(f"DB not found: {path}")
    with sqlite3.connect(str(path)) as conn:
        ensure_visibility(conn)
    print(f"[ok] visibility tables ensured at {path}")


if __name__ == "__main__":
    main()
