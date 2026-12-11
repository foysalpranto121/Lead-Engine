"""Import (old Sheet, Excel, CSV) and export (any table, or the whole workbook in the old layout)."""

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.leads import lead_filter
from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import err, has_perm, require
from app.db.models import ImportJob, Lead, User
from app.db.session import get_db
from app.schemas import ImportJobOut, ImportOptionsIn, SnapshotIn, SnapshotOut
from app.services import imports
from app.services.audit import audit
from app.services.excel_io import MAX_UPLOAD, FileError, read_any, read_snapshot
from app.services.exports import EXPORT_TABLES, export_table, export_workbook
from app.services.lead_query import LeadFilter, scope
from app.services.tables import SPECS

router = APIRouter(prefix="/data", tags=["data"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CONFIG_TABLES = ("sources", "templates", "dm_roles", "settings")  # agent set-up, not sales data


def _snapshot_dir():
    return get_settings().data_dir / "import"


async def _job(db: AsyncSession, user: User, job_id: int) -> ImportJob:
    job = await db.get(ImportJob, job_id)
    if job is None or job.org_id != user.org_id:
        raise err(404, "not_found")
    return job


async def _job_out(db: AsyncSession, job: ImportJob) -> ImportJobOut:
    out = ImportJobOut.model_validate(job)
    if job.user_id:
        u = await db.get(User, job.user_id)
        out.user_name = u.full_name if u else None
    return out


@router.get("/snapshots", response_model=list[SnapshotOut])
async def snapshots(_user: User = Depends(require("data.import"))):
    """Copies of the old Google Sheet saved on this server (taken through n8n)."""
    out = []
    for path in sorted(_snapshot_dir().glob("sheet_snapshot_*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            tabs = {name: max(len(rows) - 1, 0) for name, rows in data.get("tabs", {}).items()}
        except (ValueError, OSError):
            continue
        out.append(SnapshotOut(name=path.name, taken_at=data.get("taken_at"), size=path.stat().st_size, tabs=tabs))
    return out


@router.post("/import/snapshot", response_model=ImportJobOut)
async def import_snapshot(
    body: SnapshotIn, user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)
):
    path = _snapshot_dir() / body.name
    if not path.is_file():
        raise err(404, "not_found")
    tabs = read_snapshot(path.read_bytes())
    job = await imports.create_job(db, org_id=user.org_id, user=user, kind="sheet", filename=body.name, tabs=tabs)
    await db.commit()
    return await _job_out(db, job)


@router.post("/import/upload", response_model=ImportJobOut)
async def import_upload(
    file: UploadFile = File(...), user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)
):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise err(413, "file_too_large")
    try:
        kind, tabs = read_any(file.filename or "upload", content)
    except FileError as exc:
        raise err(422, exc.code) from exc
    if not any(len(rows) > 1 for rows in tabs.values()):
        raise err(422, "file_empty")
    job = await imports.create_job(db, org_id=user.org_id, user=user, kind=kind, filename=file.filename or "upload",
                                   tabs=tabs)
    await db.commit()
    return await _job_out(db, job)


@router.get("/import/{job_id}", response_model=ImportJobOut)
async def get_job(job_id: int, user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)):
    return await _job_out(db, await _job(db, user, job_id))


@router.put("/import/{job_id}", response_model=ImportJobOut)
async def set_options(
    job_id: int, body: ImportOptionsIn,
    user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db),
):
    """Change which table a sheet goes to, the column mapping or the duplicate rule; the preview is made again."""
    job = await _job(db, user, job_id)
    if job.status != "preview":
        raise err(409, "import_done")
    options = {"policy": body.policy, "sheets": dict(job.options.get("sheets", {}))}
    for name, opt in body.sheets.items():
        if name not in options["sheets"]:
            raise err(422, "unknown_sheet")
        current = options["sheets"][name]
        # No "table" in the request keeps the sheet's table; "table": null leaves the sheet out.
        table = opt.table if "table" in opt.model_fields_set else current.get("table")
        if table is not None and table not in SPECS:
            raise err(422, "unknown_table")
        mapping = opt.mapping
        if mapping is None or table != current.get("table"):
            mapping = None  # new table: start from the automatic mapping
        else:
            columns = set(SPECS[table].columns) if table else set()
            if any(v is not None and v not in columns for v in mapping.values()):
                raise err(422, "unknown_column")
            targets = [v for v in mapping.values() if v]
            if len(targets) != len(set(targets)):
                raise err(422, "column_twice")
        options["sheets"][name] = {"table": table, "mapping": mapping or {}}
    job.options = options
    job.summary = await imports.preview(db, job)
    # The preview fills in automatic mappings; keep them so the next change starts from what was shown.
    job.options = {
        "policy": body.policy,
        "sheets": {s["sheet"]: {"table": s["table"], "mapping": s["mapping"]} for s in job.summary["sheets"]},
    }
    await db.commit()
    return await _job_out(db, job)


@router.post("/import/{job_id}/run", response_model=ImportJobOut)
async def run_import(job_id: int, user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)):
    job = await _job(db, user, job_id)
    if job.status != "preview":
        raise err(409, "import_done")
    try:
        await imports.run_job(db, job, user)
        await db.commit()
    except Exception:
        await db.rollback()
        job = await _job(db, user, job_id)
        job.status, job.error = "failed", "server"
        await db.commit()
        raise
    return await _job_out(db, job)


@router.get("/import/{job_id}/errors")
async def error_rows(job_id: int, user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)):
    job = await _job(db, user, job_id)
    path = imports.errors_path(job.id)
    if not path.is_file():
        raise err(404, "not_found")
    return FileResponse(path, media_type=XLSX, filename=f"import-{job.id}-errors.xlsx")


@router.get("/imports", response_model=list[ImportJobOut])
async def history(user: User = Depends(require("data.import")), db: AsyncSession = Depends(get_db)):
    jobs = await db.scalars(
        select(ImportJob).where(ImportJob.org_id == user.org_id, ImportJob.status != "preview")
        .order_by(ImportJob.id.desc()).limit(30)
    )
    return [await _job_out(db, j) for j in jobs]


def _download(content: bytes, name: str, fmt: str) -> Response:
    media = "text/csv; charset=utf-8" if fmt == "csv" else XLSX
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/export/{table}")
async def export(
    table: str, request: Request,
    fmt: Literal["xlsx", "csv"] = Query(default="xlsx", alias="format"),
    f: LeadFilter = Depends(lead_filter),
    user: User = Depends(require("data.export")), db: AsyncSession = Depends(get_db),
):
    """One table. Leads follow the filters of the Leads page; contacts and calls follow the leads one may see."""
    if table not in EXPORT_TABLES:
        raise err(404, "not_found")
    if table in CONFIG_TABLES and not has_perm(user, "agents.configure"):
        raise err(403, "forbidden")  # the same people who may open these pages
    lead_stmt = None
    if table == "leads":
        lead_stmt = f.apply(scope(select(Lead.id), user), user)
    elif table in ("contacts", "calls") and not has_perm(user, "leads.read.all"):
        lead_stmt = scope(select(Lead.id), user)
    content, count = await export_table(db, user.org_id, table, fmt, lead_stmt=lead_stmt)
    audit(db, action="data.export", user=user, entity="export", entity_id=table,
          after={"table": table, "format": fmt, "rows": count}, ip=ratelimit.client_ip(request))
    await db.commit()
    return _download(content, f"lead-engine-{table}-{date.today().isoformat()}.{fmt}", fmt)


@router.get("/export-workbook")
async def export_all(
    request: Request, user: User = Depends(require("data.export", "leads.read.all")), db: AsyncSession = Depends(get_db)
):
    """Everything, in the old Google Sheet's tabs and columns."""
    content = await export_workbook(db, user.org_id)
    audit(db, action="data.export", user=user, entity="export", entity_id="workbook", after={"table": "workbook"},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return _download(content, f"lead-engine-workbook-{date.today().isoformat()}.xlsx", "xlsx")
