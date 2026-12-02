"""PostgreSQL helpers. The helpdesk OLTP source and the platinum serving store live in one server, separate databases."""
from __future__ import annotations

import os

import psycopg


def conninfo(db: str, role: str = "admin") -> str:
    host, port = os.environ.get("PG_HOST", "localhost"), os.environ.get("PG_PORT", "5432")
    if role == "helpdesk" and os.environ.get("HELPDESK_APP_USER"):
        user, pw = os.environ["HELPDESK_APP_USER"], os.environ.get("HELPDESK_APP_PASSWORD", "")
    elif role == "serving" and os.environ.get("SERVING_APP_USER"):
        user, pw = os.environ["SERVING_APP_USER"], os.environ.get("SERVING_APP_PASSWORD", "")
    else:
        user, pw = os.environ.get("PG_ADMIN_USER", "postgres"), os.environ.get("PG_ADMIN_PASSWORD", "postgres")
    return f"host={host} port={port} dbname={db} user={user} password={pw}"


def connect(db: str, role: str = "admin", autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(conninfo(db, role), autocommit=autocommit)


def ensure_database(db: str, vector: bool = False) -> None:
    with connect("postgres", autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db,)).fetchone():
            c.execute(f'CREATE DATABASE "{db}"')
    if vector:
        with connect(db, autocommit=True) as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS vector")


def drop_database(db: str) -> None:
    with connect("postgres", autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (db,))
        c.execute(f'DROP DATABASE IF EXISTS "{db}"')
