"""Tool capability kinds and built-in capability mappings.

Capability kinds describe *what* a tool can do; the registry maps these
onto concrete tool implementations so the resolver can find candidates.
"""

from __future__ import annotations

import enum


class ToolCapabilityKind(str, enum.Enum):
    """The distinct capability categories a tool can fulfil."""

    FileRead       = "FileRead"
    FileWrite      = "FileWrite"
    CodeGeneration = "CodeGeneration"
    CodeEditing    = "CodeEditing"
    Testing        = "Testing"
    Retrieval      = "Retrieval"
    Review         = "Review"
    IndexRepo      = "IndexRepo"
    PackageScaffold = "PackageScaffold"
    ProjectInfo    = "ProjectInfo"


# Maps tool name → capability kinds.  Used during auto-registration so the
# registry can index by capability without reading tool source.
BUILT_IN_CAPABILITIES: dict[str, tuple[ToolCapabilityKind, ...]] = {
    "retrieve_context": (ToolCapabilityKind.Retrieval,),
    "read_file":        (ToolCapabilityKind.FileRead,),
    "list_repo_files":  (ToolCapabilityKind.FileRead,),
    "write_and_test":   (ToolCapabilityKind.FileWrite, ToolCapabilityKind.CodeEditing),
    "run_tests":        (ToolCapabilityKind.Testing,),
    "review_code":      (ToolCapabilityKind.Review,),
    "index_repo":       (ToolCapabilityKind.IndexRepo,),
    "review_pr":        (ToolCapabilityKind.Review,),
    "generate_code":    (ToolCapabilityKind.CodeGeneration,),
    "scaffold_package": (ToolCapabilityKind.PackageScaffold,),
    "project_settings": (ToolCapabilityKind.ProjectInfo,),
}
