"""Repository Intelligence — Architecture V2.1, Phase 4A.

Public API: import everything from this package rather than from sub-modules.
"""

from agent.repository.advisor import RepositoryAdvisor
from agent.repository.advisor_models import (
    ArchitecturalOverview,
    ExplorationStrategy,
    Recommendation,
    RecommendationKind,
    RecommendationSet,
    RepositoryCoverageReport,
    SubsystemCoverage,
)
from agent.repository.cache import InMemoryRepositoryCache
from agent.repository.call_graph import CallGraph
from agent.repository.dependency_graph import DependencyGraph
from agent.repository.exceptions import (
    CacheError,
    GraphBuildError,
    ImpactAnalysisError,
    ManagerError,
    ParseError,
    RankingError,
    RepositoryError,
    SymbolNotFoundError,
)
from agent.repository.impact import ImpactAnalyzer
from agent.repository.import_graph import ImportGraph
from agent.repository.manager import (
    RepositoryManager,
    get_repository_manager,
    reset_repository_manager,
)
from agent.repository.models import (
    CallEdge,
    DependencyEdge,
    GraphEdge,
    GraphNode,
    ImpactReport,
    ImportEdge,
    MapSection,
    RepositoryFile,
    RepositoryMap,
    RepositoryMetrics,
    RepositorySnapshot,
    RepositorySymbol,
    SymbolKind,
    SymbolReference,
)
from agent.repository.parser import PythonParser
from agent.repository.providers import (
    GraphProvider,
    ImpactProvider,
    ParserProvider,
    RankingProvider,
    RepositoryProvider,
)
from agent.repository.ranking import RankingEngine
from agent.repository.repository_map import RepositoryMapBuilder
from agent.repository.symbol_graph import SymbolGraph
from agent.repository.symbol_index import SymbolIndex

__all__ = [
    # Exceptions
    "RepositoryError", "ParseError", "SymbolNotFoundError", "GraphBuildError",
    "ImpactAnalysisError", "CacheError", "RankingError", "ManagerError",
    # Models
    "SymbolKind", "GraphNode", "GraphEdge",
    "RepositorySymbol", "SymbolReference",
    "ImportEdge", "CallEdge", "DependencyEdge",
    "RepositoryFile", "RepositorySnapshot",
    "ImpactReport", "MapSection", "RepositoryMap", "RepositoryMetrics",
    # Components
    "PythonParser",
    "SymbolIndex",
    "SymbolGraph",
    "ImportGraph",
    "CallGraph",
    "DependencyGraph",
    "RepositoryMapBuilder",
    "ImpactAnalyzer",
    "RankingEngine",
    "InMemoryRepositoryCache",
    "RepositoryManager",
    # Repository Intelligence 2.0 — advisory
    "RepositoryAdvisor",
    "Recommendation", "RecommendationKind", "RecommendationSet",
    "RepositoryCoverageReport", "SubsystemCoverage",
    "ArchitecturalOverview", "ExplorationStrategy",
    # Protocols
    "ParserProvider", "GraphProvider", "ImpactProvider",
    "RankingProvider", "RepositoryProvider",
    # Singleton
    "get_repository_manager", "reset_repository_manager",
]
