import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from pg_extractor import TerraformGraphExtractor


class TestExtractorBasic(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
