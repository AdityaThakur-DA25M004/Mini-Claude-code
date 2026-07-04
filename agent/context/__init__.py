"""Context Manager — the single owner of prompt assembly (Architecture V2.1, Phase 2).

The ContextManager is the ONLY subsystem responsible for producing model-ready
context. No other subsystem may assemble prompts directly.

See docs/architecture_review_v2_1.md and docs/implementation_specification_v2_1.md.
"""

from __future__ import annotations

from agent.context.budgeting import allocate, estimate, rebalance
from agent.context.builders import (
    AssemblyBuilder,
    ConversationBuilder,
    MemoryBuilder,
    RetrievalBuilder,
    SystemPromptBuilder,
)
from agent.context.cache import (
    ContextCache,
    InMemoryContextCache,
    build_cache_key,
)
from agent.context.compressor import (
    ContextCompressor,
    NoCompression,
    SimpleCompression,
)
from agent.context.exceptions import BudgetExceededError, ContextError, ProviderError
from agent.context.manager import (
    ContextManager,
    get_context_manager,
    reset_context_manager,
)
from agent.context.models import (
    CompressionResult,
    ContextBundle,
    ContextItem,
    ContextPurpose,
    ContextSource,
    TokenBudget,
)
from agent.context.provenance import ProvenanceEntry, collect_provenance
from agent.context.providers import (
    CallableRetrievalProvider,
    ConversationProvider,
    MemoryProvider,
    NoopMemoryProvider,
    NoopRetrievalProvider,
    PromptProvider,
    RetrievalProvider,
    StaticConversationProvider,
    StaticMemoryProvider,
    StaticPromptProvider,
)

__all__ = [
    # Manager
    "ContextManager",
    "get_context_manager",
    "reset_context_manager",
    # Models
    "ContextBundle",
    "ContextItem",
    "ContextPurpose",
    "ContextSource",
    "TokenBudget",
    "CompressionResult",
    # Providers
    "RetrievalProvider",
    "MemoryProvider",
    "ConversationProvider",
    "PromptProvider",
    "CallableRetrievalProvider",
    "StaticMemoryProvider",
    "StaticConversationProvider",
    "StaticPromptProvider",
    "NoopRetrievalProvider",
    "NoopMemoryProvider",
    # Budgeting
    "allocate",
    "estimate",
    "rebalance",
    # Builders
    "SystemPromptBuilder",
    "ConversationBuilder",
    "RetrievalBuilder",
    "MemoryBuilder",
    "AssemblyBuilder",
    # Compression
    "ContextCompressor",
    "NoCompression",
    "SimpleCompression",
    # Cache
    "ContextCache",
    "InMemoryContextCache",
    "build_cache_key",
    # Provenance
    "ProvenanceEntry",
    "collect_provenance",
    # Exceptions
    "ContextError",
    "BudgetExceededError",
    "ProviderError",
]
