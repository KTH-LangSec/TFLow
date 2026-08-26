import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from pg_extractor import TerraformGraphExtractor
from propagation_graph_extractor import _iter_all_paths, _node_matches_selector


class TestExtractorBasic(unittest.TestCase):
    def test_reachability_stops_at_first_sink(self) -> None:
        adjacency = {
            "source": {"sink_a"},
            "sink_a": {"middle"},
            "middle": {"sink_b"},
        }

        paths = list(
            _iter_all_paths(
                adjacency,
                start="source",
                sinks={"sink_a", "sink_b"},
                max_depth=None,
                max_paths=None,
                allow_self=False, 
            )
        )

        self.assertEqual(paths, [["source", "sink_a"]])

    def test_basic_graph_nodes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "main.tf").write_text(
                textwrap.dedent(
                    """
                    variable "region" { default = "us-east-1" }

                    locals {
                      tag = var.region
                    }

                    output "region_out" {
                      value = local.tag
                    }
                    """
                ).strip()
                + "\n",
                encoding="utf-8",
            )

            graph = TerraformGraphExtractor(root).extract().to_dict()
            kinds = {node["kind"] for node in graph["nodes"]}
            roles = {node["semantic_role"] for node in graph["nodes"]}

            self.assertIn("variable", kinds)
            self.assertIn("local", kinds)
            self.assertIn("output", kinds)
            self.assertIn("symbol", roles)

    def test_module_source_node(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            module_dir = root / "modules" / "child"
            module_dir.mkdir(parents=True)
            (module_dir / "main.tf").write_text(
                "variable \"msg\" {}\n",
                encoding="utf-8",
            )
            (root / "main.tf").write_text(
                textwrap.dedent(
                    """
                    module "child" {
                      source = "./modules/child"
                      msg    = var.input
                    }

                    variable "input" {}
                    """
                ).strip()
                + "\n",
                encoding="utf-8",
            )

            graph = TerraformGraphExtractor(root).extract().to_dict()
            node_ids = {node["id"] for node in graph["nodes"]}
            self.assertIn("module.child.source", node_ids)

    def test_variable_metadata_and_selectors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            module_dir = root / "modules" / "child"
            module_dir.mkdir(parents=True)
            (module_dir / "variables.tf").write_text(
                'variable "names" { type = list(string) }\n',
                encoding="utf-8",
            )
            (root / "main.tf").write_text(
                textwrap.dedent(
                    """
                    variable "required_name" {
                      type = string
                      validation {
                        condition     = length(var.required_name) > 0
                        error_message = "Name must not be empty."
                      }
                    }

                    variable "optional_count" {
                      type    = number
                      default = 1
                    }

                    module "child" {
                      source = "./modules/child"
                      names  = [var.required_name]
                    }
                    """
                ).strip()
                + "\n",
                encoding="utf-8",
            )

            graph = TerraformGraphExtractor(root).extract()
            required = graph.nodes["var.required_name"]
            optional = graph.nodes["var.optional_count"]
            child = graph.nodes["module.child.var.names"]

            self.assertEqual(
                required.metadata,
                {
                    "is_root_input": True,
                    "has_default": False,
                    "has_validation": True,
                    "declared_type": "string",
                },
            )
            self.assertEqual(optional.metadata["has_default"], True)
            self.assertEqual(optional.metadata["declared_type"], "number")
            self.assertEqual(child.metadata["is_root_input"], False)
            self.assertEqual(child.metadata["declared_type"], "list(string)")

            selector = {
                "kind": "variable",
                "is_root_input": True,
                "has_default": False,
                "has_validation": True,
            }
            self.assertTrue(_node_matches_selector(required, selector))
            self.assertFalse(_node_matches_selector(optional, selector))
            self.assertFalse(_node_matches_selector(child, selector))

            serialized = graph.prefixed_copy("example").to_dict()
            serialized_required = next(
                node for node in serialized["nodes"] if node["id"] == "example::var.required_name"
            )
            self.assertEqual(serialized_required["metadata"], required.metadata)


if __name__ == "__main__":
    unittest.main()
