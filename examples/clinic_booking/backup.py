"""Резервная копия базы без остановки сервера.

    python backup.py                 # → backups/clinic-ГГГГ-ММ-ДД_ЧЧММ.db
    python backup.py /path/to/dir    # в другую папку

Старые копии (старше 30 дней) удаляются. Удобно запускать из cron раз в сутки:
    15 3 * * * cd /opt/clinic && python backup.py
"""

import os
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

KEEP_DAYS = 30


def main() -> None:
    src = os.environ.get("CLINIC_DB", str(Path(__file__).parent / "clinic.db"))
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else Path(src).parent / "backups")
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"clinic-{datetime.now():%Y-%m-%d_%H%M}.db"
    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
        s.backup(d)  # корректно даже во время записи
    for old in out_dir.glob("clinic-*.db"):
        if old.stat().st_mtime < time.time() - KEEP_DAYS * 86400:
            old.unlink()
    print(f"Копия сохранена: {dst}")


if __name__ == "__main__":
    main()
