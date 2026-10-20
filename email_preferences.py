from db import get_db

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database.db"


def setup_email_preferences():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_preferences (
            user_id INTEGER PRIMARY KEY,
            monthly_reports_enabled INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()

    print("Email preferences table created successfully!")


if __name__ == "__main__":
    setup_email_preferences()
