"""Models for Repository Intelligence 2.0 — the Repository Advisor.

These frozen Pydantic models describe what the advisor *recommends* (as opposed
to the raw structures in :mod:`agent.repository.models`, which describe what the
repository *is*). They turn Repository Intelligence from a passive lookup service
into an active reasoning input: ranked recommendations, coverage estimates, and
an architectural overview the planner can consume.

All models are frozen and use ``tuple`` for collection fields, matching the
conventions in :mod:`agent.repository.models`.
"""

from __future__ import annotations

import enum
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent.repository.models import MapSection


class RecommendationKind(str, enum.Enum):
    """What a single recommendation points the loop at."""

    File          = "file"
    Symbol        = "symbol"
    Class         = "class"
    Function      = "function"
    Test          = "test"
    Documentation = "documentation"
    EditLocation  = "edit_location"


class ExplorationStrategy(str, enum.Enum):
    """How the advisor thinks the loop should search right now.

    * ``breadth_first``     — repo barely explored; sweep high-value regions.
    * ``focused``           — a specific objective; chase the most relevant symbols.
    * ``edit_verification`` — an edit is imminent; surface likely edit sites + blast radius.
    * ``test_discovery``    — locate the tests that exercise the target.
    """

    BreadthFirst     = "breadth_first"
    Focused          = "focused"
    EditVerification = "edit_verification"
    TestDiscovery    = "test_discovery"


class Recommendation(BaseModel):
    """One ranked suggestion of what to look at (or edit) next."""

    model_config = ConfigDict(frozen=True)

    kind:       RecommendationKind
    target:     str                       # file path or qualified symbol name
    confidence: float = 0.0               # normalized 0..1
    reason:     str = ""
    file_path:  str = ""
    line:       int = 0
    signals:    dict[str, Any] = Field(default_factory=dict)  # component scores
    schema_version: int = 1


class RecommendationSet(BaseModel):
    """Ranked recommendations for a single advisory query."""

    model_config = ConfigDict(frozen=True)

    objective:       str = ""
    strategy:        ExplorationStrategy = ExplorationStrategy.Focused
    recommendations: tuple[Recommendation, ...] = ()
    generated_at:    float = Field(default_factory=time.time)
    metadata:        dict[str, Any] = Field(default_factory=dict)
    schema_version:  int = 1

    @field_validator("recommendations", mode="before")
    @classmethod
    def _coerce(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v

    def by_kind(self, kind: RecommendationKind) -> list[Recommendation]:
        """All recommendations of one kind, preserving rank order."""
        return [r for r in self.recommendations if r.kind is kind]

    def top(self, n: int = 5) -> list[Recommendation]:
        """The ``n`` highest-confidence recommendations."""
        return list(self.recommendations[:n])


class SubsystemCoverage(BaseModel):
    """Exploration coverage for one repository subsystem (map section)."""

    model_config = ConfigDict(frozen=True)

    name:           str
    total_files:    int = 0
    explored_files: int = 0
    coverage:       float = 0.0   # explored / total, 0..1
    confidence:     float = 0.0   # coverage tempered by subsystem size
    schema_version: int = 1


class RepositoryCoverageReport(BaseModel):
    """How much of the repository the loop has actually explored (Requirement 2)."""

    model_config = ConfigDict(frozen=True)

    total_files:          int = 0
    explored_files:       int = 0
    repository_coverage:  float = 0.0   # explored files / total files
    explored_coverage:    float = 0.0   # explored share of *high-value* files
    subsystems:           tuple[SubsystemCoverage, ...] = ()
    unexplored_high_value: tuple[str, ...] = ()   # file paths, ranked
    understanding_sufficient: bool = False
    generated_at:         float = Field(default_factory=time.time)
    metadata:             dict[str, Any] = Field(default_factory=dict)
    schema_version:       int = 1

    @field_validator("subsystems", "unexplored_high_value", mode="before")
    @classmethod
    def _coerce(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class ArchitecturalOverview(BaseModel):
    """A pre-edit architectural understanding of the repository (Requirement 5)."""

    model_config = ConfigDict(frozen=True)

    subsystems:          tuple[MapSection, ...] = ()   # reused from RepositoryMap
    important_files:     tuple[str, ...] = ()
    important_apis:      tuple[str, ...] = ()           # qualified names
    entry_points:        tuple[str, ...] = ()
    dependency_summary:  dict[str, Any] = Field(default_factory=dict)
    suggested_edit_scope: tuple[str, ...] = ()
    generated_at:        float = Field(default_factory=time.time)
    metadata:            dict[str, Any] = Field(default_factory=dict)
    schema_version:      int = 1

    @field_validator(
        "subsystems", "important_files", "important_apis",
        "entry_points", "suggested_edit_scope", mode="before",
    )
    @classmethod
    def _coerce(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v
