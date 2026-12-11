import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from app.core.timeutil import UTCDateTime
from app.db.models import Base
from app.db.session import dispose_engine, get_engine

config = context.config
target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    """Write the custom UTCDateTime type as a plain DateTime in migrations."""
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


def _configure(connection: Connection | None = None, url: str | None = None) -> None:
    context.configure(
        connection=connection,
        url=url,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite needs batch mode to alter tables
        render_item=render_item,
        compare_type=True,
    )


def run_offline() -> None:
    from app.core.config import get_settings

    _configure(url=get_settings().db_url)
    with context.begin_transaction():
        context.run_migrations()


def _run_sync(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = get_engine()
    async with engine.connect() as connection:
        await connection.run_sync(_run_sync)
    await dispose_engine()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
