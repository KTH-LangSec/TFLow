from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from .models import Edge, ModuleSummary, Node
from .semantic import semantic_role_for_kind


class PropagationGraph:
    """In-memory graph that deduplicates nodes and edges."""

    def __init__(self) -> None:
        self.nodes: Dict[str, Node] = {}
        self.edges: Dict[Tuple[str, str, str, Optional[str]], Edge] = {}
        self.warnings: list[str] = []
        self.module_summaries: Dict[str, ModuleSummary] = {}

    def add_node(
        self,
        node_id: str,
        kind: str,
        module_path: str,
        source_file: Optional[str] = None,
        detail: Optional[str] = None,
        semantic_role: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        definition: bool = False,
    ) -> Node:
        node = self.nodes.get(node_id)
        if node is None:
            node = Node(
                id=node_id,
                kind=kind,
                semantic_role=semantic_role or semantic_role_for_kind(kind),
                module_path=module_path,
                source_file=source_file,
                detail=detail,
                metadata=dict(metadata or {}),
            )
            self.nodes[node_id] = node
        elif definition:
            merged_metadata = dict(node.metadata)
            merged_metadata.update(metadata or {})
            node = replace(
                node,
                kind=kind,
                semantic_role=semantic_role or semantic_role_for_kind(kind),
                module_path=module_path,
                source_file=source_file or node.source_file,
                detail=detail if detail is not None else node.detail,
                metadata=merged_metadata,
            )
            self.nodes[node_id] = node
        elif metadata:
            merged_metadata = dict(node.metadata)
            merged_metadata.update(metadata)
            if merged_metadata != node.metadata:
                node = replace(node, metadata=merged_metadata)
                self.nodes[node_id] = node
        return node

    def add_edge(
        self,
        source: str,
        target: str,
        kind: str = "dataflow",
        detail: Optional[str] = None,
    ) -> None:
        if source == target:
            return
        key = (source, target, kind, detail)
        if key not in self.edges:
            self.edges[key] = Edge(source=source, target=target, kind=kind, detail=detail)

    def merge(self, other: "PropagationGraph") -> None:
        self.nodes.update(other.nodes)
        self.edges.update(other.edges)
        self.warnings.extend(other.warnings)
        self.module_summaries.update(other.module_summaries)

    def prefixed_copy(self, prefix: str) -> "PropagationGraph":
        if not prefix:
            return self

        prefixed = PropagationGraph()
        prefixed.warnings = list(self.warnings)

        for node in self.nodes.values():
            node_id = f"{prefix}::{node.id}"
            module_path = f"{prefix}::{node.module_path}" if node.module_path else prefix
            prefixed.nodes[node_id] = replace(
                node,
                id=node_id,
                module_path=module_path,
                metadata=dict(node.metadata),
            )

        for edge in self.edges.values():
            prefixed.edges[(f"{prefix}::{edge.source}", f"{prefix}::{edge.target}", edge.kind, edge.detail)] = replace(
                edge,
                source=f"{prefix}::{edge.source}",
                target=f"{prefix}::{edge.target}",
            )

        for module_path, summary in self.module_summaries.items():
            new_module_path = f"{prefix}::{module_path}" if module_path else prefix
            prefixed.module_summaries[new_module_path] = ModuleSummary(
                module_path=new_module_path,
                directory=summary.directory,
                source_files=list(summary.source_files),
                variables=set(summary.variables),
                outputs=set(summary.outputs),
                module_calls=list(summary.module_calls),
                parse_errors=list(summary.parse_errors),
            )

        return prefixed

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": {
                "node_count": len(self.nodes),
                "edge_count": len(self.edges),
            },
            "warnings": list(self.warnings),
            "nodes": [
                {
                    "id": node.id,
                    "kind": node.kind,
                    "semantic_role": node.semantic_role,
                    "module_path": node.module_path,
                    "source_file": node.source_file,
                    "detail": node.detail,
                    "metadata": dict(node.metadata),
                }
                for node in sorted(self.nodes.values(), key=lambda item: item.id)
            ],
            "edges": [
                {
                    "source": edge.source,
                    "target": edge.target,
                    "kind": edge.kind,
                    "detail": edge.detail,
                }
                for edge in sorted(
                    self.edges.values(),
                    key=lambda item: (item.source, item.target, item.kind, item.detail or ""),
                )
            ],
            "modules": {
                module_path: {
                    "directory": str(summary.directory),
                    "source_files": summary.source_files,
                    "variables": sorted(summary.variables),
                    "outputs": sorted(summary.outputs),
                    "module_calls": [
                        {
                            "label": call.label,
                            "source": call.source,
                            "args": sorted(call.args.keys()),
                            "module_path": call.module_path,
                            "source_file": call.source_file,
                        }
                        for call in summary.module_calls
                    ],
                    "parse_errors": summary.parse_errors,
                }
                for module_path, summary in sorted(self.module_summaries.items())
            },
        }

    def to_dot(self) -> str:
        lines = ["digraph terraform_propagation_graph {"]
        lines.append("  graph [rankdir=LR];")
        lines.append("  node [shape=box, fontsize=10];")

        for node in sorted(self.nodes.values(), key=lambda item: item.id):
            label = f"{node.id} ({node.kind})"
            lines.append(f"  \"{_escape_dot(node.id)}\" [label=\"{_escape_dot(label)}\"];" )

        for edge in sorted(
            self.edges.values(),
            key=lambda item: (item.source, item.target, item.kind, item.detail or ""),
        ):
            edge_label = edge.kind if edge.detail is None else f"{edge.kind}: {edge.detail}"
            lines.append(
                f"  \"{_escape_dot(edge.source)}\" -> \"{_escape_dot(edge.target)}\" "
                f"[label=\"{_escape_dot(edge_label)}\"];"
            )

        lines.append("}")
        return "\n".join(lines)


def _escape_dot(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', "\\\"")
