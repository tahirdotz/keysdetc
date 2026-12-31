"""one-time enrollment codes

One shared code let anyone who had it register as any employee, and then upload
typing as that person or delete their data. Each user now has at most one open
code of their own. Only its hash is stored, and it is cleared once used.

Laptops that are already registered keep their device token and need no code.

Revision ID: 0003_enrollment_codes
Revises: 0002

The id is not just '0003' because v3-beta briefly had another migration with that id.
"""
from alembic import op
import sqlalchemy as sa

revision = '0003_enrollment_codes'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('enroll_code_hash', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('enroll_code_expires_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'enroll_code_expires_at')
    op.drop_column('users', 'enroll_code_hash')
