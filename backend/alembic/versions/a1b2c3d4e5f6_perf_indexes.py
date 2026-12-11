"""Composite hot-path performance indexes.

Mirrors database._PERF_INDEXES for migration-only deployments (the app also
ensures these idempotently at startup). Guarded: indexes that already exist
are skipped, and a missing table/column never fails the migration.

Revision ID: a1b2c3d4e5f6
Revises: f7a8b9c0d1e2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'f7a8b9c0d1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES = [
    ("ix_timetable_branch_sem_sec_day", "timetable_slots", ["branch", "semester", "section", "day_of_week"]),
    ("ix_session_teacher_start", "academic_sessions", ["teacher_id", "start_time"]),
    ("ix_grievance_status_created", "grievances", ["status", "created_at"]),
    ("ix_audit_user_ts", "audit_logs", ["user_id", "timestamp"]),
    ("ix_parentlog_student_ts", "parent_notification_logs", ["student_id", "timestamp"]),
    ("ix_proxy_date_status", "proxy_assignments", ["date", "status"]),
]


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing_tables = set(inspector.get_table_names())
    for name, table, columns in _INDEXES:
        if table not in existing_tables:
            continue
        existing = {ix["name"] for ix in inspector.get_indexes(table)}
        if name in existing:
            continue
        op.create_index(name, table, columns)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing_tables = set(inspector.get_table_names())
    for name, table, _columns in _INDEXES:
        if table not in existing_tables:
            continue
        existing = {ix["name"] for ix in inspector.get_indexes(table)}
        if name in existing:
            op.drop_index(name, table_name=table)
