"""Import: read a file -> find its tables and columns -> preview (new / update / same / error) -> run.

Preview and run use the same plan; the run makes the plan again first, so it acts on the data as it is
then. A run is one transaction: all of it goes in, or nothing does.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import encrypt_secret, secret_hint
from app.core.timeutil import utcnow
from app.db.models import (
    Contact,
    DmRole,
    ImportJob,
    Integration,
    Lead,
    Setting,
    Source,
    User,
)
from app.services import leads as L
from app.services.audit import audit
from app.services.excel_io import Tabs, write_xlsx
from app.services.phone import normalize_phone
from app.services.tables import (
    NOT_DATA_TABS,
    SECRET_SETTING,
    SECRET_TO_INTEGRATION,
    SPECS,
    TABLE_ORDER,
    Spec,
    auto_mapping,
    detect_table,
    normalize_header,
)

POLICIES = ("fill", "overwrite", "skip")
MAX_ISSUES = 200
SAMPLE_ROWS = 5


# ---------- the files of a job ----------
def jobs_dir() -> Path:
    d = get_settings().data_dir / "import" / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_tabs(job_id: int, tabs: Tabs) -> None:
    (jobs_dir() / f"{job_id}.json").write_text(json.dumps(tabs, ensure_ascii=False), encoding="utf-8")


def load_tabs(job_id: int) -> Tabs:
    return json.loads((jobs_dir() / f"{job_id}.json").read_text(encoding="utf-8"))


def errors_path(job_id: int) -> Path:
    return jobs_dir() / f"{job_id}_errors.xlsx"


# ---------- reading values ----------
_DT_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d",
    "%d-%m-%Y", "%d.%m.%Y",
)
_TRUE = {"yes", "y", "true", "1", "on", "হ্যাঁ", "হ্যা"}
_FALSE = {"no", "n", "false", "0", "off", "না"}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def parse_int(s: str) -> int | None:
    try:
        f = float(s.replace(",", ""))
    except ValueError:
        return None
    return int(f) if f.is_integer() else None


def parse_dt(s: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError:
        pass
    for f in _DT_FORMATS:  # day first: that's how Bangladesh writes dates
        try:
            return datetime.strptime(s, f).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def parse_date(s: str) -> date | None:
    d = parse_dt(s)
    return d.date() if d else None


def parse_bool(s: str) -> bool | None:
    v = s.strip().lower()
    return True if v in _TRUE else False if v in _FALSE else None


# ---------- planning ----------
@dataclass
class RowPlan:
    row: int  # row number in the spreadsheet (the header is row 1)
    raw: list[str]
    action: str = "new"  # new | update | same | error | secret | blank
    values: dict = field(default_factory=dict)  # model attribute -> value (only cells that had something)
    extra: dict = field(default_factory=dict)  # leads: columns kept as they were
    issues: list[dict] = field(default_factory=list)
    match_id: int | None = None
    changes: dict = field(default_factory=dict)  # attribute -> new value
    label: str = ""
    key_given: bool = True  # leads: the file had a dedupe_key (else it was worked out from the row)

    def issue(self, level: str, code: str, column: str | None = None, value: object = None, **more) -> None:
        if isinstance(value, str) and len(value) > 80:
            value = value[:80] + "…"
        self.issues.append({"row": self.row, "level": level, "code": code, "column": column, "value": value, **more})


@dataclass
class SheetPlan:
    name: str
    header: list[str]
    table: str | None
    detected: str | None
    mapping: dict
    rows: list[RowPlan]
    skip_reason: str | None = None


def _convert(spec: Spec, header: list[str], mapping: dict, raw: list[str], row_no: int) -> RowPlan:
    rp = RowPlan(row=row_no, raw=raw)
    if not any(c.strip() for c in raw):
        rp.action = "blank"
        return rp
    done: set[str] = set()
    for i, h in enumerate(header):
        if h not in mapping or h in done:  # a header used twice: the first column counts
            continue
        done.add(h)
        col = mapping[h]
        v = (raw[i] if i < len(raw) else "").strip()
        if not v:
            continue
        if col is None:
            if spec.table == "leads" and str(h).strip():
                rp.extra[str(h).strip()] = v
            continue
        kind = spec.kinds.get(col, "text")
        attr = spec.attr(col)
        if kind == "int":
            n = parse_int(v)
            if n is None:
                rp.issue("warning", "bad_number", col, v)
            else:
                rp.values[attr] = n
        elif kind == "dt":
            d = parse_dt(v)
            if d is None:
                rp.issue("warning", "bad_date", col, v)
            else:
                rp.values[attr] = d
        elif kind == "date":
            d = parse_date(v)
            if d is None:
                rp.issue("warning", "bad_date", col, v)
            else:
                rp.values[attr] = d
        elif kind == "bool":
            b = parse_bool(v)
            if b is None:
                rp.issue("warning", "bad_yes_no", col, v)
            else:
                rp.values[attr] = b
        elif kind == "phone":
            p = normalize_phone(v)
            if p is None:
                rp.issue("warning", "bad_phone", col, v)
            else:
                rp.values[attr] = p
        elif kind == "email":
            e = v.lower()
            if _EMAIL.match(e):
                rp.values[attr] = e
            else:
                rp.issue("warning", "bad_email", col, v)
        elif kind == "stage":
            stage, known = L.stage_from_status(v)
            rp.values[attr] = stage
            if not known:
                rp.issue("warning", "unknown_status", col, v)
        else:
            rp.values[attr] = v
    for col in spec.required:
        if spec.attr(col) not in rp.values:
            rp.action = "error"
            rp.issue("error", "missing_value", col)
    if spec.table == "contacts" and not any(rp.values.get(a) for a in ("full_name", "email", "phone", "whatsapp")):
        rp.action = "error"
        rp.issue("error", "empty_contact")
    v = rp.values
    rp.label = str(
        {
            "leads": v.get("institution_name"),
            "contacts": v.get("full_name") or v.get("email") or v.get("phone"),
            "products": v.get("name"),
            "sources": f"{v.get('type', '')}: {v.get('value', '')}",
            "calls": v.get("institution") or v.get("ref"),
            "dm_roles": v.get("role"),
            "settings": v.get("key"),
        }.get(spec.table, v.get("ref"))
        or ""
    )[:120]
    return rp


async def _index(db: AsyncSession, org_id: int, spec: Spec) -> dict:
    """The table's rows that are already in, by the keys an incoming row is matched on."""
    t = spec.table
    if t == "leads":
        rows = (await db.execute(select(Lead.id, Lead.ref, Lead.dedupe_key).where(Lead.org_id == org_id))).all()
        return {"ref": {r.ref: r.id for r in rows}, "dedupe": {r.dedupe_key: r.id for r in rows if r.dedupe_key}}
    if t == "contacts":
        rows = (
            await db.execute(
                select(Contact.id, Contact.ref, Contact.lead_id, Contact.email, Contact.phone, Contact.full_name)
                .where(Contact.org_id == org_id)
            )
        ).all()
        natural: dict = {}
        for r in rows:
            for k in (r.email, r.phone, (r.full_name or "").lower() or None):
                if k:
                    natural.setdefault((r.lead_id, k), r.id)
        return {"ref": {r.ref: r.id for r in rows}, "natural": natural}
    if t == "sources":
        rows = (await db.execute(select(Source.id, Source.type, Source.value).where(Source.org_id == org_id))).all()
        return {"key": {(r.type, r.value): r.id for r in rows}}
    if t == "dm_roles":
        rows = (await db.execute(select(DmRole.id, DmRole.role).where(DmRole.org_id == org_id))).all()
        return {"key": {r.role.lower(): r.id for r in rows}}
    if t == "settings":
        rows = (await db.execute(select(Setting.id, Setting.key).where(Setting.org_id == org_id))).all()
        return {"key": {r.key: r.id for r in rows}}
    m = spec.model
    rows = (await db.execute(select(m.id, m.ref).where(m.org_id == org_id))).all()
    return {"ref": {r.ref: r.id for r in rows}}


def _file_key(table: str, v: dict) -> tuple:
    """What makes two rows of a file the same record."""
    if table == "leads":
        return ("ref", v["ref"]) if v.get("ref") else ("dedupe", v.get("dedupe_key"))
    if table == "sources":
        return (v.get("type"), v.get("value"))
    if table == "dm_roles":
        return ((v.get("role") or "").lower(),)
    if table == "settings":
        return (v.get("key"),)
    return (v.get("ref"),) if v.get("ref") else ("row", id(v))


def _match(table: str, index: dict, v: dict, lead_ids: dict[str, int | None]) -> int | None:
    if table == "leads":
        return index["ref"].get(v.get("ref")) or index["dedupe"].get(v.get("dedupe_key"))
    if table == "contacts":
        if v.get("ref") and v["ref"] in index["ref"]:
            return index["ref"][v["ref"]]
        lead_id = lead_ids.get(v.get("lead_ref") or "")
        for k in (v.get("email"), v.get("phone"), (v.get("full_name") or "").lower() or None):
            if k and (lead_id, k) in index["natural"]:
                return index["natural"][(lead_id, k)]
        return None
    if table == "sources":
        return index["key"].get((v.get("type"), v.get("value")))
    if table == "dm_roles":
        return index["key"].get((v.get("role") or "").lower())
    if table == "settings":
        return index["key"].get(v.get("key"))
    return index["ref"].get(v.get("ref"))


def _changes(obj, values: dict, extra: dict, policy: str) -> dict:
    if policy == "skip":
        return {}
    out = {}
    for attr, new in values.items():
        # updated_at is the app's own bookkeeping: a file sets it on new rows only.
        if attr in ("ref", "lead_ref", "updated_at"):
            continue
        old = getattr(obj, attr)
        if policy == "fill" and old in (None, ""):
            out[attr] = new
        elif policy == "overwrite" and old != new:
            out[attr] = new
    if extra and isinstance(obj, Lead):
        merged = dict(obj.extra or {})
        for k, val in extra.items():
            if policy == "overwrite" or k not in merged:
                merged[k] = val
        if merged != (obj.extra or {}):
            out["extra"] = merged
    return out


async def _lead_ref_map(db: AsyncSession, org_id: int) -> dict[str, int | None]:
    rows = (await db.execute(select(Lead.id, Lead.ref).where(Lead.org_id == org_id))).all()
    return {r.ref: r.id for r in rows}


async def plan_all(db: AsyncSession, org_id: int, tabs: Tabs, options: dict) -> list[SheetPlan]:
    policy = options.get("policy", "fill")
    plans: list[SheetPlan] = []
    for name, rows in tabs.items():
        header = [str(h) for h in rows[0]] if rows else []
        opt = options.get("sheets", {}).get(name, {})
        detected = detect_table(name, header)
        table = opt.get("table") if "table" in opt else detected
        sp = SheetPlan(name=name, header=header, table=table, detected=detected, mapping=opt.get("mapping") or {}, rows=[])
        if normalize_header(name) in NOT_DATA_TABS:
            sp.table, sp.skip_reason = None, "not_data"
        elif len(rows) < 2:
            sp.table, sp.skip_reason = None, "empty"
        elif table is None:
            sp.skip_reason = "unknown" if detected is None else "excluded"
        elif not sp.mapping:
            sp.mapping = auto_mapping(SPECS[table], header)
        plans.append(sp)

    lead_ids = await _lead_ref_map(db, org_id)  # ref -> id; refs that are new in this file -> None
    seen: dict[str, dict[tuple, RowPlan]] = {}
    order = {t: i for i, t in enumerate(TABLE_ORDER)}
    for sp in sorted((p for p in plans if p.table), key=lambda p: order[p.table]):
        spec = SPECS[sp.table]
        index = await _index(db, org_id, spec)
        seen_t = seen.setdefault(sp.table, {})
        body = tabs[sp.name][1:]
        for i, raw in enumerate(body, start=2):
            rp = _convert(spec, sp.header, sp.mapping, [str(c) for c in raw], i)
            sp.rows.append(rp)
            if rp.action in ("blank", "error"):
                continue
            v = rp.values
            if sp.table == "leads" and not v.get("dedupe_key"):
                rp.key_given = False
                v["dedupe_key"] = L.dedupe_key_for(v.get("website"), v.get("institution_name"), v.get("city"))
            if sp.table in ("contacts", "calls") and v.get("lead_ref") and v["lead_ref"] not in lead_ids:
                rp.issue("warning", "lead_not_found", "lead_id", v["lead_ref"])
            if sp.table == "settings" and SECRET_SETTING.search(v.get("key", "")):
                rp.action = "secret"
                continue
            key = _file_key(sp.table, v)
            first = seen_t.get(key)
            if first is not None:
                if first.values == v and first.extra == rp.extra:
                    rp.action = "same"
                    rp.issue("info", "exact_duplicate", first_row=first.row)
                    continue
                if sp.table == "contacts" and v.get("ref"):
                    n = 2
                    while _file_key("contacts", {**v, "ref": f"{v['ref']}-{n}"}) in seen_t:
                        n += 1
                    rp.issue("warning", "duplicate_id_renamed", "contact_id", v["ref"], new=f"{v['ref']}-{n}")
                    v["ref"] = f"{v['ref']}-{n}"
                    key = _file_key("contacts", v)
                else:
                    rp.action = "error"
                    rp.issue("error", "duplicate_in_file", first_row=first.row)
                    continue
            if sp.table == "leads" and v.get("dedupe_key"):
                dk = ("dedupe", v["dedupe_key"])
                other = seen_t.get(dk)
                if other is not None and other is not rp:
                    rp.action = "error"
                    rp.issue("error", "duplicate_in_file", first_row=other.row)
                    continue
                seen_t[dk] = rp
            seen_t[key] = rp
            rp.match_id = _match(sp.table, index, v, lead_ids)
            if sp.table == "leads" and rp.match_id is None and v.get("ref"):
                lead_ids.setdefault(v["ref"], None)

        # Compare with what is in: update when the policy changes something, else same.
        matched = [rp for rp in sp.rows if rp.match_id and rp.action not in ("error", "same", "blank", "secret")]
        objs = {}
        ids = [rp.match_id for rp in matched]
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            for obj in await db.scalars(select(spec.model).where(spec.model.id.in_(chunk))):
                objs[obj.id] = obj
        for rp in matched:
            obj = objs[rp.match_id]
            values = rp.values if rp.key_given else {k: x for k, x in rp.values.items() if k != "dedupe_key"}
            rp.changes = _changes(obj, values, rp.extra, policy)
            if not rp.key_given and {"website", "institution_name", "city"} & set(rp.changes):
                # A key we work out follows the name, city and website, as when a person edits them.
                now = {a: rp.changes.get(a, getattr(obj, a)) for a in ("website", "institution_name", "city")}
                key = L.dedupe_key_for(now["website"], now["institution_name"], now["city"])
                if key != obj.dedupe_key:
                    rp.changes["dedupe_key"] = key
            rp.action = "update" if rp.changes else "same"
    return plans


def sheet_summary(sp: SheetPlan) -> dict:
    rows = [r for r in sp.rows if r.action != "blank"]
    counts = Counter(r.action for r in rows)
    issues = [i for r in rows for i in r.issues]
    return {
        "sheet": sp.name,
        "header": sp.header,
        "table": sp.table,
        "detected": sp.detected,
        "skip_reason": sp.skip_reason,
        "mapping": sp.mapping,
        "columns": list(SPECS[sp.table].columns) if sp.table else [],
        "rows": len(rows),
        "counts": {k: counts.get(k, 0) for k in ("new", "update", "same", "error", "secret")},
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
        "issues": issues[:MAX_ISSUES],
        "sample": [{"row": r.row, "action": r.action, "label": r.label} for r in rows[:SAMPLE_ROWS]],
    }


def default_options(tabs: Tabs) -> dict:
    sheets = {}
    for name, rows in tabs.items():
        header = [str(h) for h in rows[0]] if rows else []
        table = detect_table(name, header)
        sheets[name] = {"table": table, "mapping": auto_mapping(SPECS[table], header) if table else {}}
    return {"policy": "fill", "sheets": sheets}


async def preview(db: AsyncSession, job: ImportJob) -> dict:
    plans = await plan_all(db, job.org_id, load_tabs(job.id), job.options)
    return {"policy": job.options.get("policy", "fill"), "sheets": [sheet_summary(p) for p in plans]}


async def create_job(
    db: AsyncSession, *, org_id: int, user: User | None, kind: str, filename: str, tabs: Tabs
) -> ImportJob:
    job = ImportJob(org_id=org_id, user_id=user.id if user else None, kind=kind, filename=filename[:200],
                    options=default_options(tabs))
    db.add(job)
    await db.flush()
    save_tabs(job.id, tabs)
    job.summary = await preview(db, job)
    return job


# ---------- running ----------
_HISTORY = (  # timeline lines rebuilt from the Sheet's own timestamps
    ("captured_at", "captured", lambda ld: {"source": ld.source, "signal_type": ld.signal_type}),
    ("qualified_at", "qualified", lambda ld: {"intent_score": ld.intent_score, "intent_label": ld.intent_label}),
    ("digest_sent_at", "digest", lambda ld: {}),
    ("sent_at", "sent", lambda ld: {"channel": ld.channel}),
    ("reply_at", "replied", lambda ld: {"category": ld.reply_category}),
    ("handoff_at", "handoff", lambda ld: {"to": ld.handoff}),
    ("last_call_at", "call", lambda ld: {"outcome": ld.last_call_outcome}),
)


def _plausible_secret(v: str) -> bool:
    return len(v) >= 8 and " " not in v and "redacted" not in v.lower() and "paste" not in v.lower()


async def _store_secret(db: AsyncSession, org_id: int, rp: RowPlan, user: User | None, job: ImportJob) -> None:
    key, value = rp.values.get("key", ""), (rp.values.get("value") or "").strip()
    kind = SECRET_TO_INTEGRATION.get(key)
    if not kind or not _plausible_secret(value):
        rp.issue("info", "secret_not_stored", "key", key)
        return
    row = await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == kind))
    if row is not None and row.secret_enc:
        rp.issue("info", "secret_kept", "key", key)
        return
    if row is None:
        row = Integration(org_id=org_id, kind=kind, config={})
        db.add(row)
    row.secret_enc, row.secret_hint = encrypt_secret(value), secret_hint(value)
    row.status, row.last_test_message, row.updated_by_id = "untested", None, user.id if user else None
    audit(db, action="integration.set", user=user, org_id=org_id, entity="integration", entity_id=kind,
          after={"changed": ["secret"], "hint": row.secret_hint, "source": f"import #{job.id}"})
    rp.issue("info", "secret_stored", "key", key)


async def run_job(db: AsyncSession, job: ImportJob, user: User | None) -> dict:
    """Runs the import. The caller commits (or rolls back on an exception)."""
    tabs = load_tabs(job.id)
    plans = await plan_all(db, job.org_id, tabs, job.options)
    actor = "n8n" if job.kind == "sheet" else "import"
    order = {t: i for i, t in enumerate(TABLE_ORDER)}
    used_refs: dict[str, set[str]] = {}
    lead_ids: dict[str, int | None] = {}

    for sp in sorted((p for p in plans if p.table), key=lambda p: order[p.table]):
        spec = SPECS[sp.table]
        model = spec.model
        if sp.table in ("contacts", "calls"):
            lead_ids = await _lead_ref_map(db, job.org_id)
        if spec.table in ("leads", "contacts"):
            used_refs[sp.table] = set((await db.scalars(select(model.ref).where(model.org_id == job.org_id))).all())
        new_leads: list[Lead] = []
        for rp in sp.rows:
            v = rp.values
            if rp.action == "secret":
                await _store_secret(db, job.org_id, rp, user, job)
            elif rp.action == "new":
                fields = dict(v)
                if sp.table == "leads":
                    fields.setdefault("source", "import")
                    fields.setdefault("stage", "new")
                    if not fields.get("ref") or fields["ref"] in used_refs["leads"]:
                        fields["ref"] = L.new_ref()
                    used_refs["leads"].add(fields["ref"])
                    fields["extra"] = rp.extra
                elif sp.table == "contacts":
                    fields["lead_id"] = lead_ids.get(v.get("lead_ref") or "")
                    if not fields.get("ref") or fields["ref"] in used_refs["contacts"]:
                        base = v.get("lead_ref") or "C"
                        n = 1
                        while f"{base}-C{n}" in used_refs["contacts"]:
                            n += 1
                        fields["ref"] = f"{base}-C{n}"
                    used_refs["contacts"].add(fields["ref"])
                elif sp.table == "calls":
                    fields["lead_id"] = lead_ids.get(v.get("lead_ref") or "")
                obj = model(org_id=job.org_id, **fields)
                db.add(obj)
                if sp.table == "leads":
                    new_leads.append(obj)
            elif rp.action == "update":
                obj = await db.get(model, rp.match_id)
                for attr, val in rp.changes.items():
                    setattr(obj, attr, val)
                if sp.table == "contacts" and "lead_ref" in v and obj.lead_id is None:
                    obj.lead_id = lead_ids.get(v["lead_ref"])
                if sp.table == "leads":
                    L.add_event(db, obj, "import_updated", actor="import", user=user,
                                data={"job": job.id, "fields": sorted(rp.changes)})
        if new_leads:
            await db.flush()
            now = utcnow()
            for ld in new_leads:
                for attr, kind, data in _HISTORY:
                    at = getattr(ld, attr)
                    if at is not None:
                        L.add_event(db, ld, kind, actor=actor, data=data(ld), at=at)
                L.add_event(db, ld, "imported", actor="import", user=user,
                            data={"job": job.id, "file": job.filename, "stage": ld.stage}, at=now)
        await db.flush()

    # Rows that could not go in, with the reason, so they can be fixed and imported again.
    error_sheets = []
    for sp in plans:
        bad = [rp for rp in sp.rows if rp.action == "error"]
        if bad:
            width = len(sp.header)
            rows = [(rp.raw + [""] * width)[:width] + ["; ".join(issue_text(i) for i in rp.issues if i["level"] == "error")]
                    for rp in bad]
            error_sheets.append((sp.name, sp.header + ["error"], rows))
    if error_sheets:
        errors_path(job.id).write_bytes(write_xlsx(error_sheets))
    else:
        errors_path(job.id).unlink(missing_ok=True)  # never serve an old file under this job's number

    summary = {
        "policy": job.options.get("policy", "fill"),
        "sheets": [sheet_summary(p) for p in plans],
        "has_error_file": bool(error_sheets),
    }
    job.status, job.summary, job.finished_at = "done", summary, utcnow()
    added = sum(s["counts"]["new"] for s in summary["sheets"])
    updated = sum(s["counts"]["update"] for s in summary["sheets"])
    errors = sum(s["counts"]["error"] for s in summary["sheets"])
    audit(db, action="data.import", user=user, org_id=job.org_id, entity="import", entity_id=job.id,
          after={"file": job.filename, "added": added, "updated": updated, "errors": errors})
    return summary


_ISSUE_TEXT = {
    "missing_value": "'{column}' is empty",
    "empty_contact": "no name, email or phone",
    "duplicate_in_file": "same record as row {first_row}",
    "bad_number": "'{value}' in {column} is not a whole number",
    "bad_date": "'{value}' in {column} is not a date",
    "bad_yes_no": "'{value}' in {column} is not yes/no",
    "bad_phone": "'{value}' in {column} is not a phone number",
    "bad_email": "'{value}' in {column} is not an email address",
}


def issue_text(i: dict) -> str:
    template = _ISSUE_TEXT.get(i["code"], i["code"])
    try:
        return template.format(**{k: ("" if v is None else v) for k, v in i.items()})
    except (KeyError, IndexError):
        return i["code"]
