"""Database baseline. Tables are added by the stages that use them."""

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create no tables; only record the structure version."""


def downgrade() -> None:
    """There is nothing to undo."""
