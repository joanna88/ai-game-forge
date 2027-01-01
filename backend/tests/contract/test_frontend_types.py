"""The TypeScript types of the web page have to describe what the API really returns."""

import re
from types import NoneType
from typing import Any, get_args

from pydantic import BaseModel

from aigameforge.api import experiment_views, model_routes
from aigameforge.config import PROJECT_ROOT
from aigameforge.experiments import compare, config, estimate, learning, statistics, storage
from aigameforge.learning import description
from aigameforge.llm.base import LLMSettings
from aigameforge.metrics.comparison import Comparison
from aigameforge.metrics.summary import SeriesMetrics

SOURCE = PROJECT_ROOT / "frontend" / "src" / "api" / "types.ts"
MODULES = (
    experiment_views, model_routes, compare, config, estimate, learning, statistics, storage,
    description,
)  # fmt: skip


def models() -> dict[str, type[BaseModel]]:
    """Return all Pydantic models that the API can send or receive."""
    found: dict[str, type[BaseModel]] = {
        cls.__name__: cls for cls in (LLMSettings, Comparison, SeriesMetrics)
    }
    for module in MODULES:
        for name, item in vars(module).items():
            if isinstance(item, type) and issubclass(item, BaseModel):
                found[name] = item
    return found


def typescript() -> dict[str, dict[str, bool]]:
    """Return fields of every interface and whether they can be `null`."""
    source = re.sub(r"/\*.*?\*/", "", SOURCE.read_text(), flags=re.S)
    pattern = r"interface (\w+)(?:<[^{]*?>)?(?:\s+extends ([^{]+?))? \{(.*?)\n\}"
    result: dict[str, dict[str, bool]] = {}
    for name, parents, body in re.findall(pattern, source, flags=re.S):
        fields: dict[str, bool] = {}
        if parents:
            parent = re.search(r"(?:Omit|Pick)<(\w+), ([^>]+)>|(\w+)", parents)
            assert parent
            inherited = result[parent[1] or parent[3]]
            listed = set(re.findall(r'"(\w+)"', parent[2] or ""))
            picked = parents.startswith("Pick")
            fields = {k: v for k, v in inherited.items() if (k in listed) == picked}
        for field, kind in re.findall(r"^  (\w+)\??: ([^;]+);", body, flags=re.M):
            fields[field] = "null" in kind
        result[name] = fields
    return result


def _nullable(annotation: Any) -> bool:
    if hasattr(annotation, "__value__"):  # a `type X = ...` alias
        return _nullable(annotation.__value__)
    return annotation is NoneType or any(_nullable(arg) for arg in _union(annotation))


def _union(annotation: Any) -> tuple[Any, ...]:
    return get_args(annotation) if "|" in str(annotation) or "Union" in str(annotation) else ()


def test_types_agree() -> None:
    known = models()
    checked = 0
    for name, fields in typescript().items():
        if name not in known:
            continue
        checked += 1
        expected = {
            key: _nullable(field.annotation) for key, field in known[name].model_fields.items()
        }
        assert fields == expected, name
    assert checked >= 35


def test_moves_seen_live_have_the_fields_of_stored_decisions() -> None:
    from aigameforge.agents.base import Decision
    from aigameforge.experiments.arena import _described
    from aigameforge.experiments.runner import MoveEvent
    from aigameforge.games.base import Observation

    event = MoveEvent(1, 0, Observation(0, {}, "text", "key"), ("1",), Decision("1", ""), (0,), 1)
    assert _described(event).keys() == experiment_views.DecisionView.model_fields.keys()
