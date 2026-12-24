"""Optional shared journal. Use a dedicated database with a trusted search path."""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .engine import Fence


class _Statement:
    """Adapt the engine's fixed SQL statements. Values stay parameterized."""

    def __init__(self, db):
        self.db = db

    def execute(self, sql, params=()):
        return self.db.execute(sql.replace("?", "%s"), params)


class PostgresFence(Fence):
    _lock = " FOR UPDATE"

    def __init__(self, dsn: str):
        self._dsn = dsn
        self._initialize()

    def clock(self):
        # One time source across hosts. Use a separate connection for the
        # pre-dispatch check so no transaction stays open during provider I/O.
        with psycopg.connect(self._dsn, autocommit=True, connect_timeout=5) as db:
            return float(
                db.execute("SELECT extract(epoch from clock_timestamp())").fetchone()[0]
            )

    @contextmanager
    def _transaction(self, identity=None):
        with psycopg.connect(self._dsn, row_factory=dict_row, connect_timeout=5) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            db.execute("SET LOCAL lock_timeout = '10s'")
            db.execute("SET LOCAL synchronous_commit = on")
            if identity is not None:
                # An absent row cannot be protected by FOR UPDATE.
                db.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))", identity
                )
            yield _Statement(db)

    def _initialize(self):
        # Serialize concurrent first-use DDL separately from normal calls.
        with self._transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(711034061)")
            db.execute(self._schema)
