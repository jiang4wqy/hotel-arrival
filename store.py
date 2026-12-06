"""Each service owns an independent SQLite or MySQL database."""
import json
from contextlib import contextmanager

from sqlalchemy import Column, MetaData, String, Table, Text, create_engine, select
from sqlalchemy.dialects.mysql import LONGTEXT, insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateTable


class Store:
    def __init__(self, url):
        options = {"connect_timeout": 2} if make_url(url).get_backend_name() == "mysql" else {}
        self.engine = create_engine(url, pool_pre_ping=True, connect_args=options)
        self.metadata = MetaData()
        self.records = Table(
            "records", self.metadata,
            Column("id", String(40), primary_key=True),
            Column("payload", Text().with_variant(LONGTEXT(), "mysql"), nullable=False),
        )
        self._schema_ready = False

    @contextmanager
    def transaction(self):
        if not self._schema_ready:
            # Replicas may start together. Retry idempotent DDL after the database is available.
            with self.engine.begin() as conn:
                conn.execute(CreateTable(self.records, if_not_exists=True))
            self._schema_ready = True
        with self.engine.begin() as conn:
            yield conn

    def check_ready(self):
        try:
            with self.transaction() as conn:
                conn.execute(select(self.records.c.id).limit(1)).first()
        except SQLAlchemyError:
            self._schema_ready = False
            raise

    def write(self, conn, key, value):
        row = {"id": key, "payload": json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)}
        if self.engine.dialect.name == "sqlite":
            query = sqlite_insert(self.records).values(**row)
            query = query.on_conflict_do_update(index_elements=["id"], set_={"payload": query.excluded.payload})
        else:
            query = mysql_insert(self.records).values(**row)
            query = query.on_duplicate_key_update(payload=query.inserted.payload)
        conn.execute(query)

    def read(self, key):
        with self.transaction() as conn:
            payload = conn.scalar(select(self.records.c.payload).where(self.records.c.id == key))
        return json.loads(payload) if payload is not None else None

    def list_prefix(self, prefix):
        with self.transaction() as conn:
            values = conn.scalars(select(self.records.c.payload).where(self.records.c.id.startswith(prefix)))
            return [json.loads(v) for v in values]
