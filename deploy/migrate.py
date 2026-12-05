"""Import a frozen service SQLite snapshot into its own MySQL records table."""
import argparse
import os
from pathlib import Path

from sqlalchemy import Column, MetaData, String, Table, Text, create_engine, select
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.engine import URL, make_url


def migrate(source_path, target_url, role):
    if not source_path.is_file():
        raise ValueError("SQLite snapshot does not exist")
    url = make_url(target_url)
    if url.get_backend_name() != "mysql" or url.database != "hotel_" + role:
        raise ValueError("Destination must be this role's MySQL database")
    source = create_engine(URL.create("sqlite", database=str(source_path.resolve())))
    target = create_engine(url, pool_pre_ping=True)
    try:
        src = Table("records", MetaData(), autoload_with=source)
        meta = MetaData()
        dst = Table(
            "records", meta, Column("id", String(40), primary_key=True),
            Column("payload", Text().with_variant(LONGTEXT(), "mysql"), nullable=False),
            mysql_charset="utf8mb4",
        )
        meta.create_all(target)
        checked = inserted = 0
        # Retrying a successful or interrupted migration preserves identical rows.
        # A conflicting id aborts the whole data transaction before it is committed.
        with source.connect() as sc, target.begin() as tc:
            for key, payload in sc.execute(select(src.c.id, src.c.payload)):
                by_id = select(dst.c.payload).where(dst.c.id == key)
                current = tc.execute(by_id).scalar_one_or_none()
                if current is None:
                    tc.execute(dst.insert().values(id=key, payload=payload))
                    inserted += 1
                if tc.execute(by_id).scalar_one() != payload:
                    raise ValueError(f"Record {key!r} differs; target transaction rolled back")
                checked += 1
        return checked, inserted
    finally:
        source.dispose()
        target.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    role = os.environ["ROLE"]
    if role not in {"profile", "datasets", "analysis"}:
        parser.error("ROLE must identify one service")
    checked, inserted = migrate(args.snapshot, os.environ["DATABASE_URL"], role)
    print(f"{role}: verified={checked}, inserted={inserted}, identical={checked-inserted}")
