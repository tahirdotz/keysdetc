"""takeover sessions: ground truth for the impostor test

When person B types on person A's unlocked laptop, the data arrives under A's
name and the server has no way to know. Left alone it would be learned as A's
own typing, which both corrupts A's model and destroys the test.

This migration adds the record of what really happened, and a link from each
affected burst to it.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'takeover_sessions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_user_id', sa.Integer(), nullable=False),
        # null when the impostor is not an enrolled participant
        sa.Column('impostor_user_id', sa.Integer(), nullable=True),
        sa.Column('impostor_label', sa.String(length=64), nullable=False),
        sa.Column('started_at_ns', sa.BigInteger(), nullable=False),
        sa.Column('ended_at_ns', sa.BigInteger(), nullable=False),
        sa.Column('notes', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['impostor_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('takeover_sessions', schema=None) as b:
        b.create_index(b.f('ix_takeover_sessions_owner_user_id'), ['owner_user_id'])

    with op.batch_alter_table('bursts', schema=None) as b:
        b.add_column(sa.Column('takeover_session_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_bursts_takeover', 'takeover_sessions',
                             ['takeover_session_id'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('bursts', schema=None) as b:
        b.drop_constraint('fk_bursts_takeover', type_='foreignkey')
        b.drop_column('takeover_session_id')
    with op.batch_alter_table('takeover_sessions', schema=None) as b:
        b.drop_index(b.f('ix_takeover_sessions_owner_user_id'))
    op.drop_table('takeover_sessions')
