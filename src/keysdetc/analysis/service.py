"""Background V2 compare/score service owned by the C# process."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path


def start(data_dir: Path, database_url: str = "") -> None:
    database_url = database_url or os.environ.get("KEYSDETC_DATABASE_URL", "")
    if not database_url:
        return
    interval = float(os.environ.get("KEYSDETC_V2_INTERVAL_MINUTES", "60"))

    def loop() -> None:
        from .compare import compare, save_reports
        out = data_dir / "v2-reports"
        while True:
            try:
                save_reports(out, compare(database_url))
            except Exception:
                pass
            time.sleep(max(60.0, interval * 60.0))

    threading.Thread(target=loop, name="keysdetc-v2-service", daemon=True).start()
