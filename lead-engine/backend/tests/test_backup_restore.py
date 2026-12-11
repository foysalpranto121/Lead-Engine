"""Phase 6: a backup can be put back. Runs the real commands in a throwaway data folder (never the real one)."""

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _run(data: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "LE_DATABASE_URL"}
    env.update(LE_DATA_DIR=str(data), LE_SCHEDULER="false")
    return subprocess.run([sys.executable, *args], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)


def test_backup_then_restore_brings_the_data_back():
    data = Path(tempfile.mkdtemp(prefix="le-restore-"))
    assert _run(data, "-m", "alembic", "upgrade", "head").returncode == 0
    r = _run(data, "-m", "app.cli", "create-owner", "--email", "owner@x.com", "--name", "Owner", "--org-name", "Test Co")
    assert r.returncode == 0, r.stderr
    r = _run(data, "-m", "app.cli", "backup", "--note", "test")
    assert r.returncode == 0 and "checked" in r.stdout, r.stderr
    backup = next((data / "backups").glob("*_test.db"))

    db = data / "lead_engine.db"
    con = sqlite3.connect(db)
    con.execute("DELETE FROM users")  # something goes wrong after the backup
    con.commit()
    con.close()

    dry = _run(data, "-m", "app.cli", "restore", "--file", str(backup), "--check-port", "0")
    assert dry.returncode == 0 and "nothing changed" in dry.stdout
    r = _run(data, "-m", "app.cli", "restore", "--file", str(backup), "--yes", "--check-port", "0")
    assert r.returncode == 0 and "restored" in r.stdout, r.stdout + r.stderr
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM users").fetchone()[0] == 1
    con.close()
    assert len(list((data / "backups").glob("*before-restore.db"))) == 1  # the replaced database was kept

    bad = data / "not-a-backup.db"
    bad.write_bytes(b"hello")
    r = _run(data, "-m", "app.cli", "restore", "--file", str(bad), "--yes", "--check-port", "0")
    assert r.returncode != 0
