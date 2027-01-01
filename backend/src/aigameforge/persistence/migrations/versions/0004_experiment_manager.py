"""Add decisions, game order, rewards and the data needed by the queue."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Extend the tables, keeping their contents."""
    op.add_column(
        "experiments", sa.Column("kind", sa.String(), nullable=False, server_default="learning")
    )
    op.add_column("experiments", sa.Column("name", sa.String(), nullable=False, server_default=""))
    op.add_column("experiments", sa.Column("pid", sa.Integer()))
    op.create_index("ix_experiments_status", "experiments", ["status"])
    op.create_index("ix_experiments_kind", "experiments", ["kind"])
    with op.batch_alter_table("episodes") as table:
        table.alter_column("strategy_id", existing_type=sa.String(), nullable=True)
        table.add_column(sa.Column("sequence", sa.Integer(), nullable=False, server_default="0"))
        table.add_column(sa.Column("reward", sa.Float(), nullable=False, server_default="0"))
        table.add_column(sa.Column("decision_ms", sa.Float(), nullable=False, server_default="0"))
    op.execute(
        "UPDATE episodes SET sequence = numbered.sequence FROM (SELECT id, row_number() OVER "
        "(PARTITION BY experiment_id ORDER BY id) AS sequence FROM episodes) AS numbered "
        "WHERE numbered.id = episodes.id"
    )
    op.create_table(
        "decisions",
        sa.Column(
            "episode_id",
            sa.Integer(),
            sa.ForeignKey("episodes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("move", sa.Integer(), primary_key=True),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("fallback", sa.Boolean(), nullable=False),
        sa.Column("response_excerpt", sa.String(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
    )


def downgrade() -> None:
    """Remove the additions. Games without a strategy cannot be kept."""
    op.drop_table("decisions")
    op.execute("DELETE FROM episodes WHERE strategy_id IS NULL")
    with op.batch_alter_table("episodes") as table:
        table.drop_column("decision_ms")
        table.drop_column("reward")
        table.drop_column("sequence")
        table.alter_column("strategy_id", existing_type=sa.String(), nullable=False)
    op.drop_index("ix_experiments_kind", "experiments")
    op.drop_index("ix_experiments_status", "experiments")
    op.drop_column("experiments", "pid")
    op.drop_column("experiments", "name")
    op.drop_column("experiments", "kind")
