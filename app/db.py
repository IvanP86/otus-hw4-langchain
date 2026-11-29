from pathlib import Path
import sqlite3
from typing import Generator


ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = ROOT / "data" / "cinema.db"


def get_db() -> Generator[sqlite3.Connection, None, None]:
    connection = sqlite3.connect(DATABASE_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
