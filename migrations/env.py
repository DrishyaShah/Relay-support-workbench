"""Relay migrations. No implicit schema creation at application startup."""
from alembic import context
from src.relay.storage import get_engine, metadata

config = context.config

def run(connection):
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()

if context.is_offline_mode():
    raise RuntimeError('Use an online database connection for Relay migrations')
provided = config.attributes.get('connection')
if provided is not None:
    run(provided)
else:
    with get_engine().connect() as connection:
        run(connection)
