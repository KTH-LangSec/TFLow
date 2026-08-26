from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


@dataclass(frozen=True)
class Node:
    """A graph node."""

    id: str
    kind: str
    semantic_role: str
    module_path: str
    source_file: Optional[str] = None
    detail: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Edge:
    """A directed propagation edge."""

    source: str
    target: str
    kind: str = "dataflow"
    detail: Optional[str] = None


@dataclass
class ModuleCall:
    """A module block discovered in a module instance.
        This models a single `module` block use for tracking module calls to another module
    """

    label: str
    source: Optional[str]
    args: Dict[str, Any]
    module_path: str
    source_file: str


@dataclass
class ModuleSummary:
    """Bookkeeping for a parsed module instance.
        This keeps all information inside one module
    """

    module_path: str
    directory: Path
    source_files: List[str] = field(default_factory=list)
    variables: Set[str] = field(default_factory=set)
    outputs: Set[str] = field(default_factory=set)
    module_calls: List[ModuleCall] = field(default_factory=list)
    parse_errors: List[str] = field(default_factory=list)
