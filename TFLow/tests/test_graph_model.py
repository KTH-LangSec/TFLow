from __future__ import annotations

from helpers import TerraformTestCase
from pg_extractor.graph import PropagationGraph
from pg_extractor.models import ModuleSummary


class GraphModelTests(TerraformTestCase):
    def test_nodes_and_edges_are_deduplicated(self) -> None:
        graph = PropagationGraph()
        graph.add_node("var.x", "variable", "")
        graph.add_node("var.x", "variable", "")
        graph.add_node("output.x", "output", "")
        graph.add_edge("var.x", "output.x", "reference")
        graph.add_edge("var.x", "output.x", "reference")
        self.assertEqual(len(graph.nodes), 2)
        self.assertEqual(len(graph.edges), 1)

    def test_self_edges_are_discarded(self) -> None:
        graph = PropagationGraph()
        graph.add_edge("var.x", "var.x", "reference")
        self.assertFalse(graph.edges)

    def test_metadata_is_merged(self) -> None:
        graph = PropagationGraph()
        graph.add_node("var.x", "variable", "", metadata={"has_default": False})
        graph.add_node("var.x", "variable", "", metadata={"has_validation": True})
        self.assertEqual(
            graph.nodes["var.x"].metadata,
            {"has_default": False, "has_validation": True},
        )

    def test_definition_replaces_reference_location_and_kind(self) -> None:
        graph = PropagationGraph()
        graph.add_node("module.c.var.x", "module_output", "module.c", "consumer.tf")
        graph.add_node(
            "module.c.var.x",
            "variable",
            "module.c",
            "variables.tf",
            definition=True,
        )
        node = graph.nodes["module.c.var.x"]
        self.assertEqual(node.kind, "variable")
        self.assertEqual(node.source_file, "variables.tf")

    def test_merge_combines_graphs_and_warnings(self) -> None:
        left = PropagationGraph()
        right = PropagationGraph()
        left.add_node("var.a", "variable", "")
        right.add_node("var.b", "variable", "")
        right.warnings.append("warning")
        left.merge(right)
        self.assertEqual(set(left.nodes), {"var.a", "var.b"})
        self.assertEqual(left.warnings, ["warning"])

    def test_prefixed_copy_rewrites_nodes_edges_and_modules(self) -> None:
        graph = PropagationGraph()
        graph.add_node("var.x", "variable", "", "main.tf")
        graph.add_node("output.x", "output", "", "main.tf")
        graph.add_edge("var.x", "output.x", "reference")
        graph.module_summaries[""] = ModuleSummary(module_path="", directory=self.root)
        prefixed = graph.prefixed_copy("app.root")
        self.assertIn("app.root::var.x", prefixed.nodes)
        self.assertIn(("app.root::var.x", "app.root::output.x", "reference"), self.edge_tuples(prefixed))
        self.assertIn("app.root", prefixed.module_summaries)

    def test_serialization_has_counts_and_sorted_content(self) -> None:
        graph = PropagationGraph()
        graph.add_node("z", "resource", "")
        graph.add_node("a", "variable", "")
        graph.add_edge("a", "z", "reference")
        payload = graph.to_dict()
        self.assertEqual(payload["metadata"], {"node_count": 2, "edge_count": 1})
        self.assertEqual([node["id"] for node in payload["nodes"]], ["a", "z"])

    def test_dot_output_escapes_labels(self) -> None:
        graph = PropagationGraph()
        graph.add_node('var."x"', "variable", "")
        dot = graph.to_dot()
        self.assertIn('var.\\"x\\"', dot)

    def test_semantic_roles_are_assigned_by_kind(self) -> None:
        graph = PropagationGraph()
        self.assertEqual(graph.add_node("var.x", "variable", "").semantic_role, "symbol")
        self.assertEqual(graph.add_node("provider.aws", "provider_config", "").semantic_role, "control_plane")
        self.assertEqual(graph.add_node("exec", "local_exec", "").semantic_role, "sink")
        self.assertEqual(graph.add_node("file", "file_input", "").semantic_role, "artifact")


if __name__ == "__main__":
    import unittest

    unittest.main()
