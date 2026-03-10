# db/connection.py
# ─────────────────────────────────────────────────────────────────────────────
# Single place that manages the PostgreSQL connection.
# All agents import get_connection() from here — never create their own.
#
# Pattern used: context manager
#   with get_connection() as conn:
#       cur = conn.cursor()
#       cur.execute(...)
#       conn.commit()
#
# This ensures:
#   - Connection is always closed after use
#   - Errors trigger automatic rollback
#   - No connection leaks
# ─────────────────────────────────────────────────────────────────────────────

import psycopg2
import psycopg2.extras
from contextlib import contextmanager
from core.config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD


def _build_connection():
    """Create and return a raw psycopg2 connection."""
    return psycopg2.connect(
        host     = DB_HOST,
        port     = DB_PORT,
        dbname   = DB_NAME,
        user     = DB_USER,
        password = DB_PASSWORD,
    )


@contextmanager
def get_connection():
    """
    Context manager for database connections.

    Usage:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ...")
            rows = cur.fetchall()
            conn.commit()

    Automatically:
        - Opens connection
        - Commits on success
        - Rolls back on error
        - Always closes connection
    """
    conn = None
    try:
        conn = _build_connection()
        yield conn
        conn.commit()
    except psycopg2.Error as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if conn:
            conn.close()


@contextmanager
def get_cursor(cursor_factory=None):
    """
    Convenience context manager that yields a cursor directly.
    Use this when you just need to run a query and get results.

    Usage:
        with get_cursor() as cur:
            cur.execute("SELECT * FROM pdf_transactions WHERE user_id = %s", (user_id,))
            rows = cur.fetchall()

    For dict-style rows (access by column name):
        with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM pdf_transactions")
            rows = cur.fetchall()
            print(rows[0]["description"])  # access by name
    """
    conn = None
    try:
        conn = _build_connection()
        if cursor_factory:
            cur = conn.cursor(cursor_factory=cursor_factory)
        else:
            cur = conn.cursor()
        yield cur
        conn.commit()
    except psycopg2.Error as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if conn:
            conn.close()


def test_connection() -> dict:
    """
    Test the database connection and return status.
    Call this on startup to verify DB is reachable.

    Returns:
        {
            "success": True/False,
            "message": "Connected to aml_db on localhost:5432",
            "error": None or error string
        }
    """
    try:
        with get_cursor() as cur:
            # Check connection works
            cur.execute("SELECT version()")
            version = cur.fetchone()[0]

            # Check our tables exist
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name IN (
                    'users',
                    'pdf_transactions',
                    'leantech_transactions',
                    'classification_summary'
                )
                ORDER BY table_name
            """)
            tables = [row[0] for row in cur.fetchall()]

            # Check row counts
            cur.execute("SELECT COUNT(*) FROM pdf_transactions")
            pdf_count = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM pdf_transactions WHERE category IS NULL")
            pdf_pending = cur.fetchone()[0]

        return {
            "success"     : True,
            "message"     : f"Connected to {DB_NAME} on {DB_HOST}:{DB_PORT}",
            "pg_version"  : version.split(",")[0],
            "tables_found": tables,
            "pdf_total"   : pdf_count,
            "pdf_pending" : pdf_pending,
            "error"       : None,
        }

    except psycopg2.OperationalError as e:
        return {
            "success": False,
            "message": f"Could not connect to {DB_NAME} on {DB_HOST}:{DB_PORT}",
            "error"  : str(e),
        }
    except psycopg2.Error as e:
        return {
            "success": False,
            "message": "Connected but query failed — check table setup",
            "error"  : str(e),
        }
