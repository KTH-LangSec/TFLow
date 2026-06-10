#!/usr/bin/env python3
"""Terraform propagation-graph extractor CLI entrypoint."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from pg_extractor.extractor import TerraformGraphExtractor
from pg_extractor.graph import PropagationGraph
from pg_extractor.models import Node


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extract or query a Terraform propagation graph.")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--generate",
        action="store_true",
        help="Generate a propagation graph from Terraform sources",
    )
    mode_group.add_argument(
        "--query",
        action="store_true",
        help="Query reachability in an existing propagation graph",
    )
    mode_group.add_argument(
        "--paths",
        action="store_true",
        help="Print all paths that include a given node in an existing graph",
    )

    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        help="Root directory containing Terraform files (required for --generate)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("propagation-graph.json"),
        help="Path for the JSON graph output (used with --generate)",
    )
    parser.add_argument(
        "--graph",
        type=Path,
        help="Path to an existing propagation graph JSON (required for --query)",
    )
    parser.add_argument(
        "--source",
        help="Source node id to query (required for --query)",
    )
    parser.add_argument(
        "--sink",
        help="Sink node id to query (required for --query)",
    )
    parser.add_argument(
        "--node",
        help="Node id to expand into paths (required for --paths)",
    )
    parser.add_argument(
        "--max-paths",
        type=int,
        default=200,
        help="Maximum number of paths to print for --paths",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=32,
        help="Maximum recursion depth for nested local modules",
    )
    parser.add_argument(
        "--include-remote-modules",
        action="store_true",
        help="Keep unresolved remote module calls in the report instead of silently skipping them",
    )
    parser.add_argument(
        "--print-discover-roots",
        action="store_true",
        help="Print each discovered Terraform root to stderr during --generate",
    )
    parser.add_argument(
        "--path-depth",
        type=int,
        default=12,
        help="Maximum hops to search when expanding paths in --paths",
    )
    parser.add_argument(
        "--debug-module-resolution",
        action="store_true",
        help="Print module resolution decisions to stderr during --generate",
    )
    parser.add_argument(
        "--reachability-config",
        type=Path,
        help="JSON file describing source/sink pairs to summarize reachability during --generate",
    )
    parser.add_argument(
        "--reachability-output",
        type=Path,
        help="Path for reachability summary JSON (default: <graph output>.reachability.json)",
    )
    return parser


def _load_graph_edges(graph_path: Path) -> Dict[str, Set[str]]:
    with graph_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    adjacency: Dict[str, Set[str]] = {}
    for edge in payload.get("edges", []):
        source = edge.get("source")
        target = edge.get("target")
        if not source or not target:
            continue
        adjacency.setdefault(source, set()).add(target)
    return adjacency


def _load_graph_nodes(graph_path: Path) -> Set[str]:
    with graph_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return {node.get("id") for node in payload.get("nodes", []) if node.get("id")}


def _build_reverse_adjacency(adjacency: Dict[str, Set[str]]) -> Dict[str, Set[str]]:
    reverse: Dict[str, Set[str]] = {}
    for source, targets in adjacency.items():
        for target in targets:
            reverse.setdefault(target, set()).add(source)
    return reverse


def _discover_terraform_roots(base_directory: Path) -> List[Path]:
    discovered: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(base_directory):
        current_directory = Path(dirpath)
        relative_parts = current_directory.relative_to(base_directory).parts if current_directory != base_directory else ()
        if any(part == ".terraform" or part == "modules" or part.startswith(".") for part in relative_parts):
            dirnames[:] = []
            continue

        dirnames[:] = [name for name in dirnames if not name.startswith(".") and name not in {".terraform", "modules"}]
        if any(name.endswith(".tf") for name in filenames):
            discovered.append(current_directory)

    return discovered


def _root_namespace(base_directory: Path, root_directory: Path) -> str:
    if root_directory == base_directory:
        return base_directory.name or "root"
    relative = root_directory.relative_to(base_directory)
    return ".".join(relative.parts) or (base_directory.name or "root")


def _has_path(adjacency: Dict[str, Set[str]], source: str, sink: str) -> bool:
    if source == sink:
        return True
    visited: Set[str] = set()
    frontier = [source]
    while frontier:
        node = frontier.pop()
        if node in visited:
            continue
        visited.add(node)
        for neighbor in adjacency.get(node, set()):
            if neighbor == sink:
                return True
            if neighbor not in visited:
                frontier.append(neighbor)
    return False


def _collect_paths(
    adjacency: Dict[str, Set[str]],
    start: str,
    goal: str,
    max_depth: int,
    max_paths: int,
) -> List[List[str]]:
    paths: List[List[str]] = []
    if start == goal:
        return [[start]]
    stack: List[Tuple[str, List[str], Set[str]]] = [(start, [start], {start})]
    while stack and len(paths) < max_paths:
        node, path, visited = stack.pop()
        if len(path) > max_depth:
            continue
        for neighbor in adjacency.get(node, set()):
            if neighbor in visited:
                continue
            next_path = path + [neighbor]
            if neighbor == goal:
                paths.append(next_path)
                if len(paths) >= max_paths:
                    break
                continue
            stack.append((neighbor, next_path, visited | {neighbor}))
    return paths


def _collect_upstream_paths(
    reverse_adjacency: Dict[str, Set[str]],
    node: str,
    max_depth: int,
    max_paths: int,
) -> List[List[str]]:
    paths: List[List[str]] = []
    stack: List[Tuple[str, List[str], Set[str]]] = [(node, [node], {node})]
    while stack and len(paths) < max_paths:
        current, rev_path, visited = stack.pop()
        predecessors = sorted(reverse_adjacency.get(current, set()))
        if len(rev_path) - 1 >= max_depth or not predecessors:
            paths.append(list(reversed(rev_path)))
            continue

        expanded = False
        for predecessor in predecessors:
            if predecessor in visited:
                continue
            expanded = True
            stack.append((predecessor, rev_path + [predecessor], visited | {predecessor}))
        if not expanded:
            paths.append(list(reversed(rev_path)))
    return paths


def _collect_downstream_paths(
    adjacency: Dict[str, Set[str]],
    node: str,
    max_depth: int,
    max_paths: int,
) -> List[List[str]]:
    paths: List[List[str]] = []
    stack: List[Tuple[str, List[str], Set[str]]] = [(node, [node], {node})]
    while stack and len(paths) < max_paths:
        current, path, visited = stack.pop()
        successors = sorted(adjacency.get(current, set()))
        if len(path) - 1 >= max_depth or not successors:
            paths.append(path)
            continue

        expanded = False
        for successor in successors:
            if successor in visited:
                continue
            expanded = True
            stack.append((successor, path + [successor], visited | {successor}))
        if not expanded:
            paths.append(path)
    return paths


def _normalize_selector(selector: object) -> dict:
    if isinstance(selector, str):
        return {"kind": selector}
    if isinstance(selector, dict):
        return selector
    raise ValueError(f"Invalid selector entry: {selector}")


def _load_reachability_config(config_path: Path) -> dict:
    with config_path.open("r", encoding="utf-8") as handle:
        raw_text = handle.read()
    payload = json.loads(_strip_jsonc_comments(raw_text))
    if not isinstance(payload, dict) or "subclasses" not in payload:
        raise ValueError("Reachability config must be a JSON object with a 'subclasses' key")
    subclasses = payload.get("subclasses")
    if not isinstance(subclasses, list):
        raise ValueError("Reachability config 'subclasses' must be a list")
    return payload


def _strip_jsonc_comments(text: str) -> str:
    result: list[str] = []
    i = 0
    in_string = False
    escape = False
    while i < len(text):
        char = text[i]
        if in_string:
            result.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            i += 1
            continue

        if char == '"':
            in_string = True
            result.append(char)
            i += 1
            continue

        if char == "/" and i + 1 < len(text):
            next_char = text[i + 1]
            if next_char == "/":
                i += 2
                while i < len(text) and text[i] not in "\r\n":
                    i += 1
                continue
            if next_char == "*":
                i += 2
                while i + 1 < len(text) and not (text[i] == "*" and text[i + 1] == "/"):
                    i += 1
                i += 2
                continue

        result.append(char)
        i += 1

    return "".join(result)


def _node_matches_selector(node: "Node", selector: dict) -> bool:
    kind = selector.get("kind")
    if kind and node.kind != kind:
        return False
    id_regex = selector.get("id_regex")
    if id_regex:
        if not re.search(id_regex, node.id):
            return False
    return True


def _select_nodes_by_selectors(nodes: Iterable["Node"], selectors: List[object]) -> List["Node"]:
    normalized = [_normalize_selector(selector) for selector in selectors]
    matches: List["Node"] = []
    for node in nodes:
        if any(_node_matches_selector(node, selector) for selector in normalized):
            matches.append(node)
    return matches


def _build_adjacency_from_graph(graph: PropagationGraph) -> Dict[str, Set[str]]:
    adjacency: Dict[str, Set[str]] = {}
    for edge in graph.edges.values():
        adjacency.setdefault(edge.source, set()).add(edge.target)
    return adjacency


def _iter_all_paths(
    adjacency: Dict[str, Set[str]],
    start: str,
    sinks: Set[str],
    max_depth: Optional[int],
    max_paths: Optional[int],
    allow_self: bool,
) -> Iterable[List[str]]:
    if not allow_self and start in sinks:
        pass
    stack: List[Tuple[str, List[str], Set[str]]] = [(start, [start], {start})]
    emitted = 0
    while stack:
        current, path, visited = stack.pop()
        if max_depth is not None and len(path) - 1 > max_depth:
            continue
        if current in sinks and (allow_self or len(path) > 1):
            yield path
            emitted += 1
            if max_paths is not None and emitted >= max_paths:
                return
        for neighbor in adjacency.get(current, set()):
            if neighbor in visited:
                continue
            stack.append((neighbor, path + [neighbor], visited | {neighbor}))


def _summarize_reachability(
    graph: PropagationGraph,
    config_path: Path,
    output_path: Path,
) -> dict:
    config = _load_reachability_config(config_path)
    subclasses = config.get("subclasses", [])
    max_depth = config.get("max_depth")
    max_paths = config.get("max_paths")
    adjacency = _build_adjacency_from_graph(graph)
    nodes = list(graph.nodes.values())
    node_lookup = {node.id: node for node in nodes}
    root_directory = _find_common_root_directory(graph)

    summary: dict = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "node_count": len(graph.nodes),
            "edge_count": len(graph.edges),
        },
        "config_path": str(config_path),
        "subclasses": [],
        "reachable_subclasses": [],
    }

    for entry in subclasses:
        if not isinstance(entry, dict) or "id" not in entry:
            raise ValueError("Each subclass entry must be an object with an 'id'")
        sources = entry.get("sources", [])
        sinks = entry.get("sinks", [])
        if not sources or not sinks:
            raise ValueError(f"Subclass {entry.get('id')} must define 'sources' and 'sinks'")

        source_nodes = _select_nodes_by_selectors(nodes, sources)
        sink_nodes = _select_nodes_by_selectors(nodes, sinks)
        sink_ids = {node.id for node in sink_nodes}
        allow_self = bool(entry.get("allow_self"))

        paths: List[dict] = []
        for source_node in source_nodes:
            for path in _iter_all_paths(
                adjacency,
                source_node.id,
                sink_ids,
                max_depth=max_depth,
                max_paths=max_paths,
                allow_self=allow_self,
            ):
                paths.append(
                    {
                        "source": source_node.id,
                        "sink": path[-1],
                        "nodes": [
                            {
                                "id": node_id,
                                "source_file": _relativize_source_file(node_lookup.get(node_id), root_directory),
                                "module_path": node_lookup.get(node_id).module_path if node_lookup.get(node_id) else None,
                            }
                            for node_id in path
                        ],
                    }
                )

        reachable = len(paths) > 0
        source_kind_counts: Dict[str, int] = {}
        sink_kind_counts: Dict[str, int] = {}
        for entry_path in paths:
            source_id = entry_path.get("source")
            sink_id = entry_path.get("sink")
            source_kind = node_lookup.get(source_id).kind if source_id in node_lookup else "unknown"
            sink_kind = node_lookup.get(sink_id).kind if sink_id in node_lookup else "unknown"
            source_kind_counts[source_kind] = source_kind_counts.get(source_kind, 0) + 1
            sink_kind_counts[sink_kind] = sink_kind_counts.get(sink_kind, 0) + 1
        subclass_summary = {
            "id": entry.get("id"),
            "sources": sources,
            "sinks": sinks,
            "source_node_count": len(source_nodes),
            "sink_node_count": len(sink_nodes),
            "reachable": reachable,
            "path_count": len(paths),
            "reachable_path_count_by_kind": {
                "source": source_kind_counts,
                "sink": sink_kind_counts,
            },
            "paths": paths,
        }
        # print(subclass_summary)
        summary["subclasses"].append(subclass_summary)
        if reachable:
            summary["reachable_subclasses"].append(entry.get("id"))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=False)

    return summary


def _find_common_root_directory(graph: PropagationGraph) -> Optional[Path]:
    directories = [summary.directory for summary in graph.module_summaries.values() if summary.directory]
    if not directories:
        return None
    try:
        return Path(os.path.commonpath([str(path) for path in directories]))
    except ValueError:
        return None


def _relativize_source_file(node: Optional[Node], root_directory: Optional[Path]) -> Optional[str]:
    if node is None or node.source_file is None:
        return None
    source_path = Path(node.source_file)
    extract_relative = _relativize_from_extract_segment(source_path)
    if extract_relative is not None:
        return extract_relative
    if root_directory is None:
        return node.source_file
    try:
        return str(source_path.resolve().relative_to(root_directory.resolve()))
    except ValueError:
        return node.source_file


def _relativize_from_extract_segment(source_path: Path) -> Optional[str]:
    parts = source_path.parts
    for index, part in enumerate(parts):
        if "_extract_" in part:
            return str(Path(*parts[index:]))
    return None


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    if args.query:
        if args.graph is None or not args.source or not args.sink:
            print("--graph, --source, and --sink are required with --query", file=sys.stderr)
            return 2
        graph_path = args.graph.resolve()
        if not graph_path.exists() or not graph_path.is_file():
            print(f"Graph file does not exist: {graph_path}", file=sys.stderr)
            return 2
        adjacency = _load_graph_edges(graph_path)
        connected = _has_path(adjacency, args.source, args.sink)
        status = "reachable" if connected else "not reachable"
        print(f"{args.source} -> {args.sink}: {status}")
        return 0 if connected else 1

    if args.paths:
        if args.graph is None or not args.node:
            print("--graph and --node are required with --paths", file=sys.stderr)
            return 2
        graph_path = args.graph.resolve()
        if not graph_path.exists() or not graph_path.is_file():
            print(f"Graph file does not exist: {graph_path}", file=sys.stderr)
            return 2
        nodes = _load_graph_nodes(graph_path)
        if args.node not in nodes:
            print(f"Node not found in graph: {args.node}", file=sys.stderr)
            return 1
        adjacency = _load_graph_edges(graph_path)
        reverse_adjacency = _build_reverse_adjacency(adjacency)
        left_paths = _collect_upstream_paths(reverse_adjacency, args.node, args.path_depth, args.max_paths)
        right_paths = _collect_downstream_paths(adjacency, args.node, args.path_depth, args.max_paths)

        paths_printed = 0
        emitted: Set[Tuple[str, ...]] = set()
        for left in left_paths:
            for right in right_paths:
                combined = left + right[1:]
                key = tuple(combined)
                if key in emitted:
                    continue
                emitted.add(key)
                print(" -> ".join(combined))
                paths_printed += 1
                if paths_printed >= args.max_paths:
                    print(f"Stopped after {args.max_paths} paths (limit reached).", file=sys.stderr)
                    return 0

        if paths_printed == 0:
            print("No paths found that include the specified node.")
            return 1
        return 0

    if args.root is None:
        print("Root directory is required with --generate", file=sys.stderr)
        return 2
    root_directory = args.root.resolve()
    if not root_directory.exists() or not root_directory.is_dir():
        print(f"Root directory does not exist or is not a directory: {root_directory}", file=sys.stderr)
        return 2
    discovered_roots = _discover_terraform_roots(root_directory)
    if not discovered_roots:
        print(f"No Terraform roots found under: {root_directory}", file=sys.stderr)
        return 2

    graph = PropagationGraph()
    for discovered_root in discovered_roots:
        if args.print_discover_roots:
            print(f"[Root Discovery] Discovered Terraform root: {discovered_root}", file=sys.stderr)

        extractor = TerraformGraphExtractor(
            root_directory=discovered_root,
            include_remote_modules=args.include_remote_modules,
            max_depth=args.max_depth,
            debug_module_resolution=args.debug_module_resolution,
        )
        root_graph = extractor.extract()
        graph.merge(root_graph.prefixed_copy(_root_namespace(root_directory, discovered_root)))
    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(graph.to_dict(), handle, indent=2, sort_keys=False)

    dot_path = output_path.with_suffix(".dot")
    with dot_path.open("w", encoding="utf-8") as handle:
        handle.write(graph.to_dot())

    print(f"Wrote graph with {len(graph.nodes)} nodes and {len(graph.edges)} edges to {output_path}")
    print(f"Wrote graph DOT to {dot_path}")
    if args.reachability_config is not None:
        reachability_config = args.reachability_config.resolve()
        if not reachability_config.is_file():
            print(f"Reachability config does not exist: {reachability_config}", file=sys.stderr)
            return 2
        reachability_output = (
            args.reachability_output.resolve()
            if args.reachability_output is not None
            else output_path.with_suffix(".reachability.json")
        )
        _summarize_reachability(graph, reachability_config, reachability_output)
        print(f"Wrote reachability summary to {reachability_output}")
    if graph.warnings:
        print(f"Warnings: {len(graph.warnings)}", file=sys.stderr)
        for warning in graph.warnings[:10]:
            print(f"  - {warning}", file=sys.stderr)
        if len(graph.warnings) > 10:
            print(f"  - ... {len(graph.warnings) - 10} more", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())