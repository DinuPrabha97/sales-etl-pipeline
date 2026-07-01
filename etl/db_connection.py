"""
db_connection.py
-----------------
Database connection helpers for both the SQLite source and PostgreSQL warehouse.
"""

import os
import sqlite3
from pathlib import Path
from sqlalchemy import create_engine
from dotenv import load_dotenv

load_dotenv()

DB_HOST     = os.getenv("DB_HOST", "localhost")
DB_PORT     = os.getenv("DB_PORT", "5432")
DB_NAME     = os.getenv("DB_NAME", "sales_dw")
DB_USER     = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")

SQLITE_PATH = Path(__file__).resolve().parent.parent / "data" / "source_db" / "sales_source.db"


def get_source_conn() -> sqlite3.Connection:
    """Return a connection to the SQLite source (OLTP) database."""
    return sqlite3.connect(SQLITE_PATH)


def get_warehouse_engine():
    """Return a SQLAlchemy engine connected to the PostgreSQL data warehouse."""
    conn_str = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    return create_engine(conn_str)
