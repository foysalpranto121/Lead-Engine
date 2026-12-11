"""Tables out to Excel/CSV: every table in the old Sheet's column order, and the whole workbook in the
old Sheet's layout (so it can go back into Google Sheets if ever needed)."""

from datetime import date, datetime

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Lead, User
from app.services.excel_io import iso, write_csv, write_xlsx
from app.services.leads import STATUS_LABEL
from app.services.tables import SPECS, TEXT_COLUMNS

IMPORT_TAB_COLUMNS = [
    "institution_name", "institution_type", "district", "upazila", "eiin", "phone", "email", "website", "fb_page_url", "note",
]
EXPORT_TABLES = ("leads", "contacts", "products", "sources", "templates", "calls", "dm_roles", "settings")
# Tab names of the old Sheet, in its order.
WORKBOOK_TABS = (
    ("leads", "leads"), ("contacts", "contacts"), ("dm_roles", "roles"), ("settings", "settings"),
    ("sources", "sources"), ("templates", "templates"), ("products", "products"), ("calls", "calls"),
)


def to_cell(table: str, column: str, value: object) -> object:
    if value is None:
        return ""
    if SPECS[table].kinds.get(column) == "stage":
        return STATUS_LABEL.get(value, value)
    if isinstance(value, datetime):
        return iso(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "yes" if value else "no"
    return value


async def table_rows(
    db: AsyncSession, org_id: int, table: str, *, lead_stmt: Select | None = None, app_columns: bool = False
) -> tuple[list[str], list[list]]:
    """Header and rows of one table. lead_stmt (a select of Lead.id) limits leads, and the contacts and
    calls of those leads, to what the person may see. app_columns adds what only the app has (owner, extra)."""
    spec = SPECS[table]
    header = list(spec.columns)
    model = spec.model

    if table == "leads":
        stmt = select(Lead).where(Lead.org_id == org_id)
        if lead_stmt is not None:
            stmt = stmt.where(Lead.id.in_(lead_stmt))
        leads = list(await db.scalars(stmt.order_by(Lead.captured_at, Lead.id)))
        rows = [[to_cell(table, c, getattr(ld, spec.attr(c))) for c in spec.columns] for ld in leads]
        if app_columns:
            extra_keys = sorted({k for ld in leads for k in (ld.extra or {})} - set(header))
            owners = {u.id: u.email for u in await db.scalars(select(User).where(User.org_id == org_id))}
            header += extra_keys + ["owner"]
            for row, ld in zip(rows, leads, strict=True):
                row += [(ld.extra or {}).get(k, "") for k in extra_keys] + [owners.get(ld.owner_id, "")]
        return header, rows

    if table in ("contacts", "calls"):
        stmt = (
            select(model, Lead.ref)
            .outerjoin(Lead, Lead.id == model.lead_id)
            .where(model.org_id == org_id)
        )
        if lead_stmt is not None:
            stmt = stmt.where(model.lead_id.in_(lead_stmt))
        rows = []
        for obj, lead_ref in await db.execute(stmt.order_by(model.id)):
            row = []
            for c in spec.columns:
                v = (lead_ref or obj.lead_ref) if c == "lead_id" else getattr(obj, spec.attr(c))
                row.append(to_cell(table, c, v))
            rows.append(row)
        return header, rows

    objs = await db.scalars(select(model).where(model.org_id == org_id).order_by(model.id))
    return header, [[to_cell(table, c, getattr(o, spec.attr(c))) for c in spec.columns] for o in objs]


async def export_table(
    db: AsyncSession, org_id: int, table: str, fmt: str, *, lead_stmt: Select | None = None
) -> tuple[bytes, int]:
    """(file, number of rows)."""
    header, rows = await table_rows(db, org_id, table, lead_stmt=lead_stmt, app_columns=True)
    if fmt == "csv":
        return write_csv(header, rows), len(rows)
    return write_xlsx([(table, header, rows)], TEXT_COLUMNS), len(rows)


async def export_workbook(db: AsyncSession, org_id: int) -> bytes:
    sheets = []
    for table, tab in WORKBOOK_TABS:
        header, rows = await table_rows(db, org_id, table)
        sheets.append((tab, header, rows))
    sheets.append(("import", IMPORT_TAB_COLUMNS, []))
    return write_xlsx(sheets, TEXT_COLUMNS)
