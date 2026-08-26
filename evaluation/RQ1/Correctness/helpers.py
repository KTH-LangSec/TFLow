from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Mapping


TFLOW_ROOT = Path(__file__).resolve().parents[1]
if str(TFLOW_ROOT) not in sys.path:
    sys.path.insert(0, str(TFLOW_ROOT))

from pg_extractor import PropagationGraph, TerraformGraphExtractor  # noqa: E402


class TerraformTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary_directory.name)

    def tearDown(self) -> None:
        self._temporary_directory.cleanup()

    def write_files(self, files: Mapping[str, str]) -> None:
        for relative_path, content in files.items():
            path = self.root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content.strip() + "\n", encoding="utf-8")

    def write_json(self, relative_path: str, payload: object) -> None:
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def extract(self, **kwargs: object) -> PropagationGraph:
        return TerraformGraphExtractor(self.root, **kwargs).extract()

    @staticmethod
    def edge_tuples(graph: PropagationGraph) -> set[tuple[str, str, str]]:
        return {(edge.source, edge.target, edge.kind) for edge in graph.edges.values()}

    @staticmethod
    def has_path(graph: PropagationGraph, source: str, sink: str, edge_kinds: set[str] | None = None) -> bool:
        adjacency: dict[str, set[str]] = {}
        for edge in graph.edges.values():
            if edge_kinds is not None and edge.kind not in edge_kinds:
                continue
            adjacency.setdefault(edge.source, set()).add(edge.target)
        frontier = [source]
        visited: set[str] = set()
        while frontier:
            current = frontier.pop()
            if current == sink:
                return True
            if current in visited:
                continue
            visited.add(current)
            frontier.extend(adjacency.get(current, set()) - visited)
        return False
