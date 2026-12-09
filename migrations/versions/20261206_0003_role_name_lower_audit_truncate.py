"""case-insensitive role names, truncate protection for audit_logs

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db import ddl

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("uq_roles_name_lower", "roles", [sa.text("lower(name)")], unique=True)
    op.execute(ddl.AUDIT_TRUNCATE_TRIGGER)


def downgrade() -> None:
    op.execute(ddl.AUDIT_DROP_TRUNCATE_TRIGGER)
    op.drop_index("uq_roles_name_lower", table_name="roles")
