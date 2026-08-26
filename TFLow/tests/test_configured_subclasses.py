from __future__ import annotations

from helpers import TFLOW_ROOT, TerraformTestCase
from propagation_graph_extractor import _summarize_reachability


class ConfiguredSubclassTests(TerraformTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_files(
            {
                "main.tf": '''
                    variable "image" { type = string }
                    variable "project" { type = string }
                    variable "command" { type = string }
                    variable "api_token" { type = string }
                    variable "optional_image" { type = string default = "safe" }
                    variable "validated_image" {
                      type = string
                      validation {
                        condition     = length(var.validated_image) > 0
                        error_message = "required"
                      }
                    }

                    provider "google" { project = var.project }

                    data "external" "payload" {
                      program = ["printf", "{}"]
                    }
                    data "http" "shape" { url = "https://example.test/config.json" }

                    resource "example_service" "app" {
                      image = var.image
                      role  = data.external.payload.result.role
                      count = length(data.http.shape.response_body)
                    }

                    resource "null_resource" "run" {
                      provisioner "local-exec" { command = var.command }
                    }

                    locals {
                      rendered = templatefile("payload.tftpl", {
                        payload = data.external.payload.result.payload
                      })
                    }

                    output "api_token" { value = var.api_token }
                ''',
            }
        )
        self.graph = self.extract()
        self.output = self.root / "reachability.json"
        self.summary = _summarize_reachability(
            self.graph,
            TFLOW_ROOT / "source-sink-pairs.jsonc",
            self.output,
        )
        self.by_id = {entry["id"]: entry for entry in self.summary["subclasses"]}

    def test_subclass_2_1_variable_to_sensitive_attribute(self) -> None:
        paths = self.by_id["2.1"]["paths"]
        self.assertTrue(any(path["source"] == "var.image" and path["sink"].endswith(".image") for path in paths))

    def test_subclass_2_2_variable_to_provider(self) -> None:
        paths = self.by_id["2.2"]["paths"]
        self.assertTrue(any(path["source"] == "var.project" and path["sink"] == "provider.google" for path in paths))

    def test_subclass_2_3_external_data_to_attribute(self) -> None:
        paths = self.by_id["2.3"]["paths"]
        self.assertTrue(any(path["source"].startswith("data.external.payload") and path["sink"].endswith(".role") for path in paths))

    def test_subclass_3_1_variable_to_local_exec(self) -> None:
        paths = self.by_id["3.1"]["paths"]
        self.assertTrue(any(path["source"] == "var.command" and path["sink"].endswith("local-exec") for path in paths))

    def test_subclass_3_2_external_data_to_templatefile(self) -> None:
        paths = self.by_id["3.2"]["paths"]
        self.assertTrue(any(path["source"].startswith("data.external.payload") and "templatefile" in path["sink"] for path in paths))

    def test_subclass_3_3_http_data_to_count(self) -> None:
        paths = self.by_id["3.3"]["paths"]
        self.assertTrue(any(path["source"].startswith("data.http.shape") and path["sink"].endswith(".count") for path in paths))

    def test_subclass_4_1_secret_named_variable_to_output(self) -> None:
        paths = self.by_id["4.1"]["paths"]
        self.assertTrue(any(path["source"] == "var.api_token" and path["sink"] == "output.api_token" for path in paths))

    def test_defaulted_and_validated_variables_are_excluded_from_untrusted_root_sources(self) -> None:
        selected_2_1_sources = {node.id for node in self.graph.nodes.values() if node.id in {path["source"] for path in self.by_id["2.1"]["paths"]}}
        self.assertNotIn("var.optional_image", selected_2_1_sources)
        self.assertNotIn("var.validated_image", selected_2_1_sources)

    def test_all_configured_subclasses_have_ground_truth_reachability(self) -> None:
        self.assertEqual(set(self.summary["reachable_subclasses"]), {"2.1", "2.2", "2.3", "3.1", "3.2", "3.3", "4.1"})


if __name__ == "__main__":
    import unittest

    unittest.main()
