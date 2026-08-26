from __future__ import annotations

import json

from helpers import TerraformTestCase
from pg_extractor.graph import PropagationGraph
from propagation_graph_extractor import (
    VALUE_FLOW_EDGE_KINDS,
    _build_adjacency_from_graph,
    _iter_all_paths,
    _load_reachability_config,
    _node_matches_selector,
    _select_nodes_by_selectors,
    _strip_jsonc_comments,
    _summarize_reachability,
)


class ReachabilityTests(TerraformTestCase):
    def summarize(self, graph: PropagationGraph, config_text: str) -> dict:
        config = self.root / "pairs.jsonc"
        output = self.root / "reachability.json"
        config.write_text(config_text.strip() + "\n", encoding="utf-8")
        return _summarize_reachability(graph, config, output)

    def test_jsonc_comment_stripping_preserves_comment_markers_in_strings(self) -> None:
        raw = '{"url":"https://example.test/a//b",// comment\n"value":1/* block */}'
        self.assertEqual(json.loads(_strip_jsonc_comments(raw)), {"url": "https://example.test/a//b", "value": 1})

    def test_reachability_config_validation(self) -> None:
        path = self.root / "config.jsonc"
        path.write_text('{"subclasses": []}', encoding="utf-8")
        self.assertEqual(_load_reachability_config(path), {"subclasses": []})
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            _load_reachability_config(path)

    def test_selector_matches_kind_regex_and_flat_metadata(self) -> None:
        self.write_files({"main.tf": 'variable "token" { type = string }'})
        node = self.extract().nodes["var.token"]
        self.assertTrue(
            _node_matches_selector(
                node,
                {
                    "kind": "variable",
                    "id_regex": r"var\.token$",
                    "is_root_input": True,
                    "has_default": False,
                    "has_validation": False,
                },
            )
        )
        self.assertFalse(_node_matches_selector(node, {"kind": "variable", "has_default": True}))

    def test_selector_supports_nested_metadata_and_string_shorthand(self) -> None:
        self.write_files({"main.tf": 'variable "x" { type = string } output "x" { value = var.x }'})
        graph = self.extract()
        variables = _select_nodes_by_selectors(graph.nodes.values(), [{"metadata": {"declared_type": "string"}}])
        outputs = _select_nodes_by_selectors(graph.nodes.values(), ["output"])
        self.assertIn("var.x", {node.id for node in variables})
        self.assertEqual({node.id for node in outputs}, {"output.x"})

    def test_all_simple_paths_are_enumerated_without_cycles(self) -> None:
        adjacency = {"s": {"a", "b"}, "a": {"t", "s"}, "b": {"t"}}
        paths = {tuple(path) for path in _iter_all_paths(adjacency, "s", {"t"}, None, None, False)}
        self.assertEqual(paths, {("s", "a", "t"), ("s", "b", "t")})

    def test_depth_and_path_limits_are_enforced(self) -> None:
        adjacency = {"s": {"a", "b"}, "a": {"t"}, "b": {"t"}}
        self.assertEqual(list(_iter_all_paths(adjacency, "s", {"t"}, 1, None, False)), [])
        self.assertEqual(len(list(_iter_all_paths(adjacency, "s", {"t"}, None, 1, False))), 1)

    def test_allow_self_controls_zero_hop_paths(self) -> None:
        self.assertEqual(list(_iter_all_paths({}, "s", {"s"}, None, None, False)), [])
        self.assertEqual(list(_iter_all_paths({}, "s", {"s"}, None, None, True)), [["s"]])

    def test_direct_reference_is_reported_end_to_end(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "image" { type = string }
                    resource "example_service" "app" { image = var.image }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id": "test",
                  "sources": [{"kind":"variable"}],
                  "sinks": [{"kind":"attribute", "id_regex":"[.]image$"}]
                }] }
            ''',
        )
        result = summary["subclasses"][0]
        self.assertEqual(result["path_count"], 1)
        self.assertEqual([node["id"] for node in result["paths"][0]["nodes"]], ["var.image", "example_service.app.image"])

    def test_structural_attribute_to_base_edges_are_not_value_flow(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "project" { type = string }
                    resource "example_account" "app" { project = var.project name = "fixed" }
                    output "whole_resource" { value = example_account.app }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id":"negative",
                  "sources":[{"kind":"variable"}],
                  "sinks":[{"kind":"output"}]
                }] }
            ''',
        )
        self.assertEqual(summary["subclasses"][0]["path_count"], 0)

    def test_depends_on_does_not_create_a_value_path(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "cicd_project" { type = string }
                    resource "example_api" "enabled" { project = var.cicd_project }
                    resource "example_account" "app" {
                      name       = "fixed"
                      depends_on = [example_api.enabled]
                    }
                    resource "example_service" "app" { service_account = example_account.app.email }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id":"negative",
                  "sources":[{"kind":"variable"}],
                  "sinks":[{"kind":"attribute", "id_regex":"[.]service_account$"}]
                }] }
            ''',
        )
        self.assertEqual(summary["subclasses"][0]["path_count"], 0)

    def test_ordering_paths_can_be_requested_explicitly(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    resource "example_source" "x" { value = "x" }
                    resource "example_target" "x" { depends_on = [example_source.x] value = "x" }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id":"ordering",
                  "sources":[{"kind":"resource", "id_regex":"example_source[.]x$"}],
                  "sinks":[{"kind":"depends_on"}],
                  "edge_kinds":["ordering"]
                }] }
            ''',
        )
        self.assertEqual(summary["subclasses"][0]["path_count"], 1)

    def test_templatefile_argument_reaches_templatefile_sink(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "name" { type = string }
                    locals { rendered = templatefile("x.tftpl", { name = var.name }) }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id":"template",
                  "sources":[{"kind":"variable"}],
                  "sinks":[{"kind":"templatefile"}]
                }] }
            ''',
        )
        self.assertEqual(summary["subclasses"][0]["path_count"], 1)

    def test_provider_aliases_produce_two_distinct_paths(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "a" { type = string }
                    variable "b" { type = string }
                    provider "google" { alias = "a" billing_project = var.a }
                    provider "google" { alias = "b" billing_project = var.b }
                ''',
            }
        )
        summary = self.summarize(
            self.extract(),
            '''
                { "subclasses": [{
                  "id":"providers",
                  "sources":[{"kind":"variable"}],
                  "sinks":[{"kind":"provider_config"}]
                }] }
            ''',
        )
        result = summary["subclasses"][0]
        self.assertEqual(result["path_count"], 2)
        self.assertEqual({path["sink"] for path in result["paths"]}, {"provider.google.a", "provider.google.b"})

    def test_default_value_flow_adjacency_excludes_structural_and_ordering_edges(self) -> None:
        graph = PropagationGraph()
        graph.add_edge("a", "b", "reference")
        graph.add_edge("b", "c", "attribute-to-base")
        graph.add_edge("c", "d", "ordering")
        adjacency = _build_adjacency_from_graph(graph, set(VALUE_FLOW_EDGE_KINDS))
        self.assertEqual(adjacency, {"a": {"b"}})

    def test_invalid_edge_kind_configuration_is_rejected(self) -> None:
        self.write_files({"main.tf": 'variable "x" { type = string } output "x" { value = var.x }'})
        with self.assertRaises(ValueError):
            self.summarize(
                self.extract(),
                '''
                    { "subclasses": [{
                      "id":"bad", "sources":[{"kind":"variable"}],
                      "sinks":[{"kind":"output"}], "edge_kinds":"reference"
                    }] }
                ''',
            )


if __name__ == "__main__":
    import unittest

    unittest.main()
