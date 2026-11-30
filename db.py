"""SQLite helpers. The database is a single file, eshop.db, next to this script."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).parent #parent of the current file
DB_PATH = ROOT / "eshop.db"
Error = sqlite3.Error #error class for sqlite3


def as_dict(cur: sqlite3.Cursor, row: tuple) -> dict:
    """Turn one row from a tuple into a dict: ("P01", "Pulse 6") -> {"product_id": "P01", "name": "Pulse 6"}."""
    result = {}
    for column, value in zip(cur.description, row):
        result[column[0]] = value             # column[0] is the column name
    return result


def connect() -> sqlite3.Connection: #opens a connection to the database, returns a connection object
    con = sqlite3.connect(DB_PATH)
    con.row_factory = as_dict # at tuple to dict, easier to read and doesnt break if column order changes
    con.execute("PRAGMA foreign_keys = ON") #enforce foreign key constraints
    return con


@contextmanager
def cursor(commit: bool = False): #opens up a connection and hands the cursor to the caller, commits if asked, always closes the connection
    """Yield a cursor whose rows are dicts; commit on success if asked, always close."""
    con = connect()
    cur = con.cursor()
    try:
        yield cur
        if commit:
            con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close() #all or nothing, ACID , transaction 


def query(sql: str, params: tuple = ()) -> list[dict]: #returns a list of dicts, each dict is a row, keys are column names, values are the values in that row
    with cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()



def execute(sql: str, params: tuple = ()) -> int: #executes a write statement and returns the number of affected rows
    """Run a write statement; return the affected row count."""
    with cursor(commit=True) as cur:
        cur.execute(sql, params)
        return cur.rowcount


def init_db() -> None:
    """(Re)create all tables and load the seed data."""
    con = sqlite3.connect(DB_PATH)
    for name in ("schema.sql", "seed.sql"):
        con.executescript((ROOT / "sql" / name).read_text())
    con.commit()
    con.close()


if __name__ == "__main__":
    init_db()
    print(f"Created {DB_PATH.name}")
    
# would be using PostgreSQL, but SQLite is easier to set up for a small project.