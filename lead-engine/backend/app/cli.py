"""Admin commands.

  python -m app.cli init-env                      write backend/.env with fresh secret keys (once)
  python -m app.cli create-owner --email E --name N --org-name O [--org-slug S]
  python -m app.cli reset-password --email E      new temporary password, must change at login
  python -m app.cli reset-2fa --email E           lost phone: turn 2FA off (an Admin sets it up again)
  python -m app.cli import-sheet --file F         import a saved copy of the old Sheet (or .xlsx/.csv)
  python -m app.cli backup [--note N]             copy the database to data/backups/ (safe while running)
  python -m app.cli restore --file F [--yes]      put a backup back (stop the API first; the current
                                                  database is backed up before it is replaced)

Both resets sign the account out of every device. They need this machine, which already
holds the database and .env, so they are the recovery path when nobody can sign in.
"""

import argparse
import asyncio
import base64
import os
import secrets
import string
import sys

from app.core.config import BACKEND_DIR


def _temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14))
        if any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw):
            return pw


def init_env() -> None:
    path = BACKEND_DIR / ".env"
    if path.exists():
        sys.exit(f"{path} already exists; not overwriting (it holds the keys that decrypt stored secrets).")
    fernet_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    path.write_text(
        "# LEAD ENGINE backend settings. Keep this file private; back it up with the database.\n"
        f"LE_SECRET_KEY={secrets.token_urlsafe(48)}\n"
        f"LE_ENCRYPTION_KEY={fernet_key}\n"
        "LE_ENV=dev\n"
        "LE_PUBLIC_BASE_URL=http://localhost:5173\n",
        encoding="utf-8",
    )
    print(f"wrote {path}")


async def create_owner(email: str, name: str, org_name: str, org_slug: str) -> None:
    from sqlalchemy import select

    from app.core.rbac import Role, Status
    from app.core.security import hash_password
    from app.db.models import Organization, User
    from app.db.session import dispose_engine, sessionmaker

    async with sessionmaker()() as db:
        org = await db.scalar(select(Organization).where(Organization.slug == org_slug))
        if org is None:
            org = Organization(slug=org_slug, name=org_name)
            db.add(org)
            await db.flush()
        email = email.lower()
        if await db.scalar(select(User).where(User.email == email)):
            sys.exit(f"user {email} already exists")
        password = _temp_password()
        db.add(
            User(
                org_id=org.id,
                email=email,
                password_hash=hash_password(password),
                full_name=name,
                role=Role.admin,
                status=Status.active,
                is_org_owner=True,
                is_platform_owner=True,
                must_change_password=True,
            )
        )
        await db.commit()
    await dispose_engine()
    print(f"owner created: {email} (org '{org_name}', slug '{org_slug}')")
    print(f"temporary password: {password}")
    print("It must be changed at first login; 2FA setup follows.")


async def _sign_out_everywhere(db, user) -> int:
    from sqlalchemy import select

    from app.core.timeutil import utcnow
    from app.db.models import Session

    sessions = list(await db.scalars(select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))))
    for s in sessions:
        s.revoked_at = utcnow()
    user.failed_logins = 0
    user.locked_until = None
    return len(sessions)


async def reset_password(email: str) -> None:
    from sqlalchemy import select

    from app.core.security import hash_password
    from app.db.models import User
    from app.db.session import dispose_engine, sessionmaker
    from app.services.audit import audit

    async with sessionmaker()() as db:
        user = await db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            sys.exit(f"no user {email}")
        password = _temp_password()
        user.password_hash = hash_password(password)
        user.must_change_password = True
        devices = await _sign_out_everywhere(db, user)
        audit(db, action="user.cli_reset_password", org_id=user.org_id, entity="user", entity_id=user.id,
              after={"email": user.email, "signed_out": devices})
        await db.commit()
    await dispose_engine()
    print(f"temporary password for {email}: {password}")
    print(f"signed out of {devices} device(s); the password must be changed at the next sign-in.")


async def reset_2fa(email: str) -> None:
    """For a lost phone. An Admin is asked to set 2FA up again (new phone) right after signing in."""
    from sqlalchemy import select

    from app.db.models import User
    from app.db.session import dispose_engine, sessionmaker
    from app.services.audit import audit

    async with sessionmaker()() as db:
        user = await db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            sys.exit(f"no user {email}")
        user.totp_enabled = False
        user.totp_secret_enc = None
        devices = await _sign_out_everywhere(db, user)
        audit(db, action="user.cli_reset_2fa", org_id=user.org_id, entity="user", entity_id=user.id,
              after={"email": user.email, "signed_out": devices})
        await db.commit()
    await dispose_engine()
    print(f"2FA is off for {email}; signed out of {devices} device(s).")
    print("Sign in with the password, then set 2FA up again with the new phone.")


async def import_sheet(path: str, org_slug: str, policy: str) -> None:
    """Imports a saved copy of the old Sheet (or an .xlsx/.csv) as the System, like the Data page does."""
    from pathlib import Path

    from sqlalchemy import select

    from app.db.models import Organization
    from app.db.session import dispose_engine, sessionmaker
    from app.services import imports
    from app.services.excel_io import FileError, read_any

    p = Path(path)
    if not p.is_file():
        sys.exit(f"no file {path}")
    try:
        kind, tabs = read_any(p.name, p.read_bytes())
    except FileError as exc:
        sys.exit(f"can't read {path}: {exc.code}")
    async with sessionmaker()() as db:
        org = await db.scalar(select(Organization).where(Organization.slug == org_slug))
        if org is None:
            sys.exit(f"no company '{org_slug}'")
        job = await imports.create_job(db, org_id=org.id, user=None, kind=kind, filename=p.name, tabs=tabs)
        job.options = {**job.options, "policy": policy}
        summary = await imports.run_job(db, job, None)
        await db.commit()
        job_id = job.id
    await dispose_engine()
    for s in summary["sheets"]:
        c = s["counts"]
        if s["table"]:
            print(f"{s['sheet']:12} -> {s['table']:9} new {c['new']:4}  update {c['update']:4}  same {c['same']:4}"
                  f"  error {c['error']:3}  warnings {s['warnings']}")
        else:
            print(f"{s['sheet']:12} skipped ({s['skip_reason']})")
    if summary["has_error_file"]:
        print("rows that could not go in:", imports.errors_path(job_id))
    print(f"import #{job_id} done")


def backup(note: str | None) -> None:
    """Copies the SQLite database, WAL included, to data/backups/. Safe while the app is running."""
    import re
    import sqlite3
    from datetime import datetime
    from pathlib import Path

    from app.core.config import get_settings

    settings = get_settings()
    url = settings.db_url
    if not url.startswith("sqlite"):
        sys.exit("backup copies SQLite only; use your database's own backup tool")
    src = Path(url.split(":///", 1)[1])
    if not src.is_file():
        sys.exit(f"no database at {src}")
    out_dir = settings.data_dir / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = re.sub(r"[^a-z0-9]+", "-", (note or "").lower()).strip("-")[:40]
    dst = out_dir / f"lead_engine_{datetime.now():%Y-%m-%d_%H%M%S}{'_' + tag if tag else ''}.db"
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    try:
        a.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")  # one self-contained file, no -wal/-shm beside it
        ok = b.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        a.close()
        b.close()
    if ok != "ok":
        sys.exit(f"backup written but the copy failed its check: {ok}")
    print(f"backup: {dst} ({dst.stat().st_size // 1024} KB, checked)")


def _check_copy(path) -> dict:
    """Opens a database file read-only: its check, its schema version and a few counts."""
    import sqlite3

    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro&immutable=1", uri=True)  # reading leaves no -wal/-shm
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        version = con.execute("SELECT version_num FROM alembic_version").fetchone()
        counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608 (fixed table names)
                  for t in ("organizations", "users", "leads") if con.execute(
                      "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()}
    finally:
        con.close()
    return {"ok": ok, "version": version[0] if version else None, "counts": counts}


def _api_answers(port: int) -> bool:
    import socket

    if not port:
        return False
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def restore(file: str, yes: bool, port: int) -> None:
    """Replaces the database with a backup. The API must be stopped; the current database is backed up first."""
    import sqlite3
    from pathlib import Path

    from app.core.config import get_settings

    src = Path(file)
    if not src.is_file():
        sys.exit(f"no backup at {src}")
    info = _check_copy(src)
    if info["ok"] != "ok" or not info["version"]:
        sys.exit(f"this file is not a usable LEAD ENGINE backup (check: {info['ok']}, version: {info['version']})")
    url = get_settings().db_url
    if not url.startswith("sqlite"):
        sys.exit("restore handles SQLite only")
    live = Path(url.split(":///", 1)[1])
    print(f"backup: {src.name}  version {info['version']}  {info['counts']}")
    if live.is_file():
        print(f"now:    {live}  {_check_copy(live)['counts']}")
    if not yes:
        print("nothing changed: run again with --yes to put this backup in place")
        return
    if _api_answers(port):
        sys.exit(f"the API is running (port {port}): close the LEAD ENGINE API window first")
    if live.is_file():
        backup("before-restore")
    a, b = sqlite3.connect(f"file:{src.as_posix()}?mode=ro&immutable=1", uri=True), sqlite3.connect(live)
    try:
        a.backup(b)
        ok = b.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        a.close()
        b.close()
    if ok != "ok":
        sys.exit(f"restored, but the database failed its check: {ok}")
    print(f"restored {src.name} -> {live}. Start the app again (start.cmd brings the schema up to date).")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-env")
    p = sub.add_parser("create-owner")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--org-name", required=True)
    p.add_argument("--org-slug", default="eduvas")
    p = sub.add_parser("reset-password")
    p.add_argument("--email", required=True)
    p = sub.add_parser("reset-2fa")
    p.add_argument("--email", required=True)
    p = sub.add_parser("import-sheet")
    p.add_argument("--file", required=True)
    p.add_argument("--org-slug", default="eduvas")
    p.add_argument("--policy", choices=("fill", "overwrite", "skip"), default="fill")
    p = sub.add_parser("backup")
    p.add_argument("--note")
    p = sub.add_parser("restore")
    p.add_argument("--file", required=True)
    p.add_argument("--yes", action="store_true")
    p.add_argument("--check-port", type=int, default=8000, help="refuse while something answers here (0: skip)")
    args = parser.parse_args()
    if args.cmd == "init-env":
        init_env()
    elif args.cmd == "create-owner":
        asyncio.run(create_owner(args.email, args.name, args.org_name, args.org_slug))
    elif args.cmd == "reset-password":
        asyncio.run(reset_password(args.email))
    elif args.cmd == "reset-2fa":
        asyncio.run(reset_2fa(args.email))
    elif args.cmd == "import-sheet":
        asyncio.run(import_sheet(args.file, args.org_slug, args.policy))
    elif args.cmd == "backup":
        backup(args.note)
    elif args.cmd == "restore":
        restore(args.file, args.yes, args.check_port)


if __name__ == "__main__":
    main()
