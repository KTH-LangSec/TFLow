from __future__ import annotations

from helpers import TerraformTestCase


class ModuleWiringTests(TerraformTestCase):
    def test_local_module_input_and_output_are_wired_end_to_end(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "message" { type = string }
                    module "child" { source = "./child" message = var.message }
                    output "result" { value = module.child.result }
                ''',
                "child/main.tf": '''
                    variable "message" { type = string }
                    locals { transformed = upper(var.message) }
                    output "result" { value = local.transformed }
                ''',
            }
        )
        graph = self.extract()
        expected = {
            ("var.message", "module.child.message", "reference"),
            ("module.child.message", "module.child.var.message", "module-input"),
            ("module.child.var.message", "module.child.local.transformed", "reference"),
            ("module.child.local.transformed", "module.child.output.result", "reference"),
            ("module.child.output.result", "module.child.result", "module-output"),
            ("module.child.result", "output.result", "reference"),
        }
        self.assertTrue(expected.issubset(self.edge_tuples(graph)))

    def test_child_variable_kind_and_location_do_not_depend_on_file_order(self) -> None:
        self.write_files(
            {
                "main.tf": 'module "child" { source = "./child" value = "x" }',
                "child/a_consumer.tf": 'output "value" { value = var.value }',
                "child/z_variables.tf": 'variable "value" { type = string }',
            }
        )
        graph = self.extract()
        node = graph.nodes["module.child.var.value"]
        self.assertEqual(node.kind, "variable")
        self.assertTrue((node.source_file or "").endswith("z_variables.tf"))

    def test_nested_local_modules_propagate_through_two_boundaries(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "x" { type = string }
                    module "one" { source = "./one" x = var.x }
                    output "x" { value = module.one.x }
                ''',
                "one/main.tf": '''
                    variable "x" { type = string }
                    module "two" { source = "../two" x = var.x }
                    output "x" { value = module.two.x }
                ''',
                "two/main.tf": '''
                    variable "x" { type = string }
                    output "x" { value = var.x }
                ''',
            }
        )
        graph = self.extract()
        value_edges = {"reference", "module-input", "module-output"}
        self.assertTrue(self.has_path(graph, "var.x", "output.x", value_edges))
        self.assertIn("module.one.module.two.var.x", graph.nodes)

    def test_two_calls_to_same_directory_get_distinct_instances(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    module "a" { source = "./child" value = "a" }
                    module "b" { source = "./child" value = "b" }
                ''',
                "child/main.tf": 'variable "value" { type = string } output "value" { value = var.value }',
            }
        )
        graph = self.extract()
        self.assertIn("module.a.var.value", graph.nodes)
        self.assertIn("module.b.var.value", graph.nodes)
        self.assertNotEqual("module.a.var.value", "module.b.var.value")

    def test_module_base_source_count_for_each_and_depends_on_nodes(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "items" { type = map(string) }
                    resource "example_ready" "x" { value = "ready" }
                    module "child" {
                      source     = "./child"
                      for_each   = var.items
                      value      = each.value
                      depends_on = [example_ready.x]
                    }
                ''',
                "child/main.tf": 'variable "value" { type = string }',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["module.child"].kind, "module")
        self.assertEqual(graph.nodes["module.child.source"].kind, "module_source")
        self.assertEqual(graph.nodes["module.child.for_each"].kind, "module_input")
        self.assertEqual(graph.nodes["module.child.depends_on"].kind, "depends_on")
        self.assertIn(
            ("example_ready.x", "module.child.depends_on", "ordering"),
            self.edge_tuples(graph),
        )

    def test_unresolved_remote_module_is_retained_with_warning(self) -> None:
        self.write_files(
            {"main.tf": 'module "remote" { source = "hashicorp/consul/aws" version = "0.11.0" }'}
        )
        graph = self.extract(include_remote_modules=True)
        self.assertIn("module.remote", graph.nodes)
        self.assertTrue(any("Remote module source not resolved" in warning for warning in graph.warnings))

    def test_remote_module_manifest_resolves_installed_module(self) -> None:
        self.write_files(
            {
                "main.tf": 'module "remote" { source = "example/child/test" value = "x" }',
                ".terraform/modules/remote/main.tf": 'variable "value" { type = string } output "value" { value = var.value }',
            }
        )
        self.write_json(
            ".terraform/modules/modules.json",
            {
                "Modules": [
                    {"Key": "", "Source": "", "Dir": "."},
                    {
                        "Key": "remote",
                        "Source": "example/child/test",
                        "Dir": ".terraform/modules/remote",
                    },
                ]
            },
        )
        graph = self.extract(include_remote_modules=True)
        self.assertIn("module.remote.var.value", graph.nodes)
        self.assertFalse(any("not resolved" in warning for warning in graph.warnings))

    def test_maximum_module_depth_is_reported(self) -> None:
        self.write_files(
            {
                "main.tf": 'module "one" { source = "./one" }',
                "one/main.tf": 'module "two" { source = "../two" }',
                "two/main.tf": 'variable "x" { type = string }',
            }
        )
        graph = self.extract(max_depth=1)
        summary = graph.module_summaries["module.one.module.two"]
        self.assertTrue(any("maximum recursion depth" in error for error in summary.parse_errors))

    def test_module_directory_cycle_is_detected(self) -> None:
        self.write_files(
            {
                "main.tf": 'module "loop" { source = "." }',
            }
        )
        graph = self.extract()
        summary = graph.module_summaries["module.loop"]
        self.assertTrue(any("Cycle detected" in error for error in summary.parse_errors))


if __name__ == "__main__":
    import unittest

    unittest.main()
