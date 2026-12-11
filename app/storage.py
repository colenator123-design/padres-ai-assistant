import sqlite3
from pathlib import Path

from app.models import BriefResponse


class BriefStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS run_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    generated_at TEXT NOT NULL,
                    requested_date TEXT NOT NULL,
                    team_id INTEGER NOT NULL,
                    used_llm INTEGER NOT NULL,
                    message TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS delivery_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    delivered_at TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    detail TEXT
                )
                """
            )

    def save(self, brief: BriefResponse) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO run_log
                    (generated_at, requested_date, team_id, used_llm, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    brief.generated_at.isoformat(),
                    brief.facts.report_date.isoformat(),
                    brief.facts.team_id,
                    int(brief.used_llm),
                    brief.message,
                ),
            )

    def count_successful_deliveries(self, year_month: str, channel: str) -> int:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) FROM delivery_log
                WHERE substr(delivered_at, 1, 7) = ?
                  AND channel = ?
                  AND success = 1
                """,
                (year_month, channel),
            ).fetchone()
        return int(row[0]) if row else 0

    def save_delivery(
        self,
        delivered_at: str,
        channel: str,
        success: bool,
        detail: str,
    ) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO delivery_log (delivered_at, channel, success, detail)
                VALUES (?, ?, ?, ?)
                """,
                (delivered_at, channel, int(success), detail),
            )

