"""Initial schema baseline

Revision ID: 936bf0d8a8f7
Revises:
Create Date: 2026-10-22 22:01:45.769057

Upgrades are guarded by table existence: databases created before Alembic
tracking (by Base.metadata.create_all at app startup) receive the alters,
while a brand-new empty database skips them and is fully built by the
follow-up fill-missing revision.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '936bf0d8a8f7'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if 'academic_sessions' in existing_tables:
        try:
            with op.batch_alter_table('academic_sessions', schema=None) as batch_op:
                batch_op.alter_column('session_type',
                       existing_type=sa.VARCHAR(length=9),
                       type_=sa.Enum('lecture', 'practical', 'test', 'guest_lecture', name='sessiontype'),
                       existing_nullable=True)
                batch_op.alter_column('conducted_by_name',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                batch_op.alter_column('custom_subject_name',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                batch_op.alter_column('notes',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
        except Exception:
            # Pre-Alembic PostgreSQL/create_all databases already carry matching columns/enums.
            pass

    if 'attendance_logs' in existing_tables:
        existing_uqs = {uc.get('name') for uc in inspector.get_unique_constraints('attendance_logs')}
        try:
            with op.batch_alter_table('attendance_logs', schema=None) as batch_op:
                batch_op.alter_column('status_tag',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True,
                       existing_server_default=sa.text("'PRESENT'"))
                batch_op.alter_column('remarks',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                if 'uq_session_student' not in existing_uqs:
                    batch_op.create_unique_constraint('uq_session_student', ['session_id', 'student_id'])
        except Exception:
            pass

    if 'grievances' in existing_tables:
        try:
            with op.batch_alter_table('grievances', schema=None) as batch_op:
                batch_op.alter_column('id',
                       existing_type=sa.INTEGER(),
                       nullable=False,
                       autoincrement=True)
                batch_op.alter_column('document_url',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                batch_op.alter_column('document_name',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                batch_op.drop_index('ix_grievances_ticket_id')
                batch_op.create_index(batch_op.f('ix_grievances_ticket_id'), ['ticket_id'], unique=True)
                batch_op.create_index(batch_op.f('ix_grievances_id'), ['id'], unique=False)
        except Exception:
            # create_all-built databases already carry ix_grievances_id;
            # this baseline block must remain a safe no-op there.
            pass

    if 'student_profiles' in existing_tables:
        try:
            with op.batch_alter_table('student_profiles', schema=None) as batch_op:
                batch_op.alter_column('parent_email',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
                batch_op.alter_column('photo_thumbnail',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
        except Exception:
            pass

    if 'teacher_profiles' in existing_tables:
        try:
            with op.batch_alter_table('teacher_profiles', schema=None) as batch_op:
                batch_op.alter_column('phone_number',
                       existing_type=sa.TEXT(),
                       type_=sa.String(),
                       existing_nullable=True)
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if 'teacher_profiles' in existing_tables:
        with op.batch_alter_table('teacher_profiles', schema=None) as batch_op:
            batch_op.alter_column('phone_number',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)

    if 'student_profiles' in existing_tables:
        with op.batch_alter_table('student_profiles', schema=None) as batch_op:
            batch_op.alter_column('photo_thumbnail',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)
            batch_op.alter_column('parent_email',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)

    if 'grievances' in existing_tables:
        try:
            with op.batch_alter_table('grievances', schema=None) as batch_op:
                batch_op.drop_index(batch_op.f('ix_grievances_id'))
                batch_op.drop_index(batch_op.f('ix_grievances_ticket_id'))
                batch_op.create_index('ix_grievances_ticket_id', ['ticket_id'], unique=False)
                batch_op.alter_column('document_name',
                       existing_type=sa.String(),
                       type_=sa.TEXT(),
                       existing_nullable=True)
                batch_op.alter_column('document_url',
                       existing_type=sa.String(),
                       type_=sa.TEXT(),
                       existing_nullable=True)
                batch_op.alter_column('id',
                       existing_type=sa.INTEGER(),
                       nullable=True,
                       autoincrement=True)
        except Exception:
            pass

    if 'attendance_logs' in existing_tables:
        with op.batch_alter_table('attendance_logs', schema=None) as batch_op:
            batch_op.drop_constraint('uq_session_student', type_='unique')
            batch_op.alter_column('remarks',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)
            batch_op.alter_column('status_tag',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True,
                   existing_server_default=sa.text("'PRESENT'"))

    if 'academic_sessions' in existing_tables:
        with op.batch_alter_table('academic_sessions', schema=None) as batch_op:
            batch_op.alter_column('notes',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)
            batch_op.alter_column('custom_subject_name',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)
            batch_op.alter_column('conducted_by_name',
                   existing_type=sa.String(),
                   type_=sa.TEXT(),
                   existing_nullable=True)
            batch_op.alter_column('session_type',
                   existing_type=sa.Enum('lecture', 'practical', 'test', 'guest_lecture', name='sessiontype'),
                   type_=sa.VARCHAR(length=9),
                   existing_nullable=True)
