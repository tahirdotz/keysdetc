"""Server settings, all from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    database_url: str = "postgresql+psycopg://keysdetc:keysdetc@localhost:5432/keysdetc"
    admin_key: str = ""              # X-API-Key for the CBS / dashboard / admin calls
    enrollment_code: str = ""        # shared secret the agents present when registering
    tz_offset_hours: float = 6.0     # Asia/Dhaka; used only to bucket "per day" statistics
    enroll_min_keys: int = 5000      # provisional "ready" threshold, refined in phase 4
    enroll_min_days: int = 3         # ...and typing on at least this many different days
    tolerance_minutes: int = 15      # after "Yes, it's me"
    max_body_bytes: int = 20_000_000

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        s = cls(
            database_url=e("KEYSDETC_DATABASE_URL", cls.database_url),
            admin_key=e("KEYSDETC_ADMIN_KEY", ""),
            enrollment_code=e("KEYSDETC_ENROLLMENT_CODE", ""),
            tz_offset_hours=float(e("KEYSDETC_TZ_OFFSET_HOURS", "6")),
            enroll_min_keys=int(e("KEYSDETC_ENROLL_MIN_KEYS", "5000")),
            enroll_min_days=int(e("KEYSDETC_ENROLL_MIN_DAYS", "3")),
            tolerance_minutes=int(e("KEYSDETC_TOLERANCE_MINUTES", "15")),
        )
        return s

    def check(self) -> None:
        missing = [n for n, v in (("KEYSDETC_ADMIN_KEY", self.admin_key),
                                  ("KEYSDETC_ENROLLMENT_CODE", self.enrollment_code)) if len(v) < 8]
        if missing:
            raise SystemExit(f"Set {', '.join(missing)} (at least 8 characters each) before starting the server.")
