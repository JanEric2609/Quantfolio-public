from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, engine_from_config, pool

from app.foundation.core.config import get_settings
from app.foundation.core.db import Base
from app.foundation.models import entities  # noqa: F401

config = context.config
if config.config_file_name is not None:
    # Keep loggers created before the migration run (the app's, pytest's
    # caplog) working; fileConfig disables them by default.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
# configparser treats "%" as interpolation, so a percent-encoded password in
# DATABASE_URL must be escaped before it goes into the config.
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))


def run_migrations_offline() -> None:
    url = get_settings().database_url
    is_sqlite = url.startswith("sqlite")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=is_sqlite,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_on(connection: Connection) -> None:
    is_sqlite = connection.dialect.name == "sqlite"
    if connection.dialect.name == "postgresql":
        # Fail fast instead of queueing behind an open transaction (which would also block every query
        # that arrives after the ALTER TABLE); a failed deploy is retried, a silent 24-minute wait is not.
        connection.exec_driver_sql("SET lock_timeout = '60s'")
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # A caller (the live-Postgres migration test) may hand over its own
    # connection, e.g. one scoped to a throwaway schema.
    supplied = config.attributes.get("connection")
    if supplied is not None:
        _run_on(supplied)
        return
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        _run_on(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

