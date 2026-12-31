"""individual-key digraph events"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "<copy the revision id from 0002_takeover_sessions.py>"


def upgrade() -> None:
    op.create_table(
        "key_digraph_events",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("device_id", sa.Integer, sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("burst_id", sa.String(36), sa.ForeignKey("bursts.burst_id"), nullable=False),
        sa.Column("key_a", sa.SmallInteger, nullable=False),
        sa.Column("key_b", sa.SmallInteger, nullable=False),
        sa.Column("dwell_a_ns", sa.BigInteger, nullable=False),
        sa.Column("dd_ns", sa.BigInteger, nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("layout", sa.String(16), nullable=False),
    )
    op.create_index("ix_keydigraph_user", "key_digraph_events", ["user_id"])
    op.create_index("ix_keydigraph_burst", "key_digraph_events", ["burst_id"])


def downgrade() -> None:
    op.drop_table("key_digraph_events")
