"""Give the agents in stored settings their new identifiers."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NAMES = {
    "rule_based": "fixed_rules",
    "learning_value": "score_table",
    "learning_reflective": "llm_notes",
}


def upgrade() -> None:
    """Replace the old identifiers with the new ones."""
    _rename(NAMES)


def downgrade() -> None:
    """Bring the old identifiers back."""
    _rename({new: old for old, new in NAMES.items()})


def _rename(names: dict[str, str]) -> None:
    """Change identifiers of agents in the settings of all experiments.

    Args:
        names: Present identifiers with the ones that replace them.
    """
    connection = op.get_bind()
    for identifier, text in connection.execute(sa.text("SELECT id, config FROM experiments")).all():
        config = json.loads(text)
        for part in (config, *config.get("players", ())):
            for field in ("agent_id", "opponent_id"):
                if part.get(field) in names:
                    part[field] = names[part[field]]
        connection.execute(
            sa.text("UPDATE experiments SET config = :config WHERE id = :id"),
            {"config": json.dumps(config), "id": identifier},
        )
