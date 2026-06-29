"""Incremental Index Manager — Architecture V2.1, Phase 4B.

Public API for the index sub-package.
"""

from agent.repository.index.cache import IndexCache
from agent.repository.index.exceptions import (
    CacheVersionError,
    FingerprintError,
    IndexError,
    ManifestError,
    RebuildError,
    SchedulerError,
)
from agent.repository.index.fingerprint import FingerprintEngine
from agent.repository.index.index_manager import (
    IndexManager,
    get_index_manager,
    reset_index_manager,
)
from agent.repository.index.manifest import RepositoryManifest
from agent.repository.index.metrics import IndexMetricsCollector
from agent.repository.index.models import (
    ChangeKind,
    ChangeSet,
    FileChange,
    FileFingerprint,
    IndexMetrics,
)
from agent.repository.index.providers import (
    FingerprintProvider,
    ManifestStore,
    RepositoryCacheProvider,
    SchedulerProvider,
    WatcherProvider,
)
from agent.repository.index.rebuild import RebuildEngine
from agent.repository.index.scheduler import IncrementalScheduler
from agent.repository.index.watcher import FileWatcher, PollingFileWatcher

__all__ = [
    # Exceptions
    "IndexError", "ManifestError", "FingerprintError",
    "SchedulerError", "RebuildError", "CacheVersionError",
    # Models
    "ChangeKind", "FileFingerprint", "FileChange", "ChangeSet", "IndexMetrics",
    # Components
    "FingerprintEngine",
    "RepositoryManifest",
    "IncrementalScheduler",
    "RebuildEngine",
    "IndexCache",
    "IndexMetricsCollector",
    "IndexManager",
    "PollingFileWatcher",
    # Protocols
    "FileWatcher",
    "ManifestStore", "FingerprintProvider", "WatcherProvider",
    "SchedulerProvider", "RepositoryCacheProvider",
    # Singleton
    "get_index_manager", "reset_index_manager",
]
