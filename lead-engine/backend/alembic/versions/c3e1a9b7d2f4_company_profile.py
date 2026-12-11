"""company profile and agent names

Revision ID: c3e1a9b7d2f4
Revises: 6d675e09092f
Create Date: 2026-12-05 12:00:00

Every company that existed before this change is Eduvas (LEAD ENGINE was its own tool), so each gets the
education template: its agents keep working exactly as before. Its old `company_info` setting becomes the
company description.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "c3e1a9b7d2f4"
down_revision = "6d675e09092f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("organizations", sa.Column("industry", sa.String(length=200), nullable=True))
    op.add_column("organizations", sa.Column("profile", sa.JSON(), nullable=True))
    op.add_column("organizations", sa.Column("agent_names", sa.JSON(), nullable=True))

    from app.services.profile import template

    conn = op.get_bind()
    education = json.dumps(template("education"), ensure_ascii=False)
    for (org_id,) in conn.execute(sa.text("SELECT id FROM organizations")).fetchall():
        info = conn.execute(
            sa.text("SELECT value FROM settings WHERE org_id = :o AND key = 'company_info'"), {"o": org_id}
        ).scalar()
        conn.execute(
            sa.text("UPDATE organizations SET profile = :p, agent_names = '{}', industry = :i, "
                    "description = COALESCE(description, :d) WHERE id = :o"),
            {"p": education, "i": "Education software", "d": (info or "").strip() or None, "o": org_id},
        )


def downgrade() -> None:
    with op.batch_alter_table("organizations") as b:
        b.drop_column("agent_names")
        b.drop_column("profile")
        b.drop_column("industry")
        b.drop_column("description")
