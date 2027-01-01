"""Storing the model chosen by the user."""

from dataclasses import asdict, dataclass

from sqlalchemy.orm import Session

from aigameforge.persistence.database import Database
from aigameforge.persistence.models import ActiveModelRow


@dataclass(frozen=True, slots=True)
class ActiveModel:
    """The chosen model and its parameters.

    Attributes:
        provider: Identifier of the provider, e.g. `ollama`.
        model: Identifier of the model at the provider.
        temperature: Randomness of responses.
        max_tokens: Maximum length of a response.
        timeout_seconds: Time allowed for a response.
    """

    provider: str
    model: str
    temperature: float
    max_tokens: int
    timeout_seconds: float


def load_active_model(database: Database) -> ActiveModel | None:
    """Return the chosen model, or `None` when none has been chosen.

    Args:
        database: The application database.

    Returns:
        The model with its parameters.
    """
    with Session(database.engine) as session:
        row = session.get(ActiveModelRow, 1)
        if row is None:
            return None
        return ActiveModel(
            row.provider, row.model, row.temperature, row.max_tokens, row.timeout_seconds
        )


def save_active_model(database: Database, choice: ActiveModel) -> None:
    """Replace the chosen model.

    Args:
        database: The application database.
        choice: The model and its parameters.
    """
    with Session(database.engine) as session, session.begin():
        session.merge(ActiveModelRow(id=1, **asdict(choice)))
