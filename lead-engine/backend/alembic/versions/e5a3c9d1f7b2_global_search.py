"""search sources by country, feeds and their outcome

Revision ID: e5a3c9d1f7b2
Revises: d4f2b8c1e6a7
Create Date: 2026-12-05 18:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = "e5a3c9d1f7b2"
down_revision = "d4f2b8c1e6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sources", sa.Column("country", sa.String(length=2), nullable=True))
    op.add_column("sources", sa.Column("options", sa.JSON(), nullable=True))
    op.add_column("sources", sa.Column("last_result", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sources") as b:
        b.drop_column("last_result")
        b.drop_column("options")
        b.drop_column("country")
