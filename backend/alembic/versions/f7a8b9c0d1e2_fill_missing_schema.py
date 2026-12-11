"""Fill any schema objects missing from pre-Alembic databases.

Existing deployments were created by Base.metadata.create_all() at app
startup, so this revision only creates missing tables and adds missing
columns; it never alters or drops existing data.

Revision ID: f7a8b9c0d1e2
Revises: 936bf0d8a8f7
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import models


revision: str = 'f7a8b9c0d1e2'
down_revision: Union[str, None] = '936bf0d8a8f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Create any tables that did not exist when the DB was first built.
    models.Base.metadata.create_all(bind=bind)

    # 2. Add any columns missing from pre-existing tables (nullable so that
    #    populated rows never violate a NOT NULL constraint; application
    #    defaults fill values on insert).
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    for table in models.Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_columns = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_columns:
                continue
            with op.batch_alter_table(table.name) as batch_op:
                batch_op.add_column(
                    sa.Column(column.name, column.type, nullable=True)
                )


def downgrade() -> None:
    # Additive-only baseline fill; dropping columns/tables here could destroy
    # live data on databases that predate Alembic tracking.
    pass
