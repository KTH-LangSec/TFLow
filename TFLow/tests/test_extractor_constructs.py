from __future__ import annotations

from helpers import TerraformTestCase


class ExtractorConstructTests(TerraformTestCase):
    def test_variable_metadata_covers_required_default_validated_and_complex_types(self) -> None:
        self.write_files(
            {
                "variables.tf": '''
                    variable "required" { type = string }
                    variable "optional" { type = number default = 3 }
                    variable "validated" {
                      type = string
                      validation {
                        condition     = length(var.validated) > 2
                        error_message = "too short"
                      }
                    }
                    variable "object_value" { type = object({ name = string, ports = list(number) }) }
                ''',
            }
        )
        graph = self.extract()
        required = graph.nodes["var.required"].metadata
        optional = graph.nodes["var.optional"].metadata
        validated = graph.nodes["var.validated"].metadata
        self.assertEqual(required["declared_type"], "string")
        self.assertFalse(required["has_default"])
        self.assertTrue(optional["has_default"])
        self.assertTrue(validated["has_validation"])
        self.assertIn("object", graph.nodes["var.object_value"].metadata["declared_type"])

    def test_declaration_location_wins_over_first_reference(self) -> None:
        self.write_files(
            {
                "a_consumer.tf": 'output "x" { value = var.x }',
                "z_variables.tf": 'variable "x" { type = string }',
            }
        )
        graph = self.extract()
        self.assertTrue((graph.nodes["var.x"].source_file or "").endswith("z_variables.tf"))

    def test_variable_local_output_chain(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "name" { type = string }
                    locals { normalized = upper(var.name) }
                    output "name" { value = local.normalized }
                ''',
            }
        )
        graph = self.extract()
        edges = self.edge_tuples(graph)
        self.assertIn(("var.name", "local.normalized", "reference"), edges)
        self.assertIn(("local.normalized", "output.name", "reference"), edges)

    def test_conditional_for_expression_and_function_arguments_all_flow(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "enabled" { type = bool }
                    variable "items" { type = list(string) }
                    variable "fallback" { type = string }
                    locals {
                      values = var.enabled ? [for x in var.items : upper(x)] : [var.fallback]
                    }
                ''',
            }
        )
        graph = self.extract()
        edges = self.edge_tuples(graph)
        for source in ("var.enabled", "var.items", "var.fallback"):
            self.assertIn((source, "local.values", "reference"), edges)

    def test_resource_and_data_attributes_have_precise_nested_nodes(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "image" { type = string }
                    data "example_lookup" "current" { query = var.image }
                    resource "example_service" "app" {
                      template {
                        containers { image = var.image }
                      }
                    }
                ''',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["data.example_lookup.current"].kind, "data")
        sink = "example_service.app.template.containers.image"
        self.assertEqual(graph.nodes[sink].kind, "attribute")
        self.assertIn(("var.image", sink, "reference"), self.edge_tuples(graph))

    def test_repeated_nested_blocks_share_schema_node_without_cross_field_flow(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "first" { type = string }
                    variable "second" { type = string }
                    resource "example_service" "app" {
                      env { name = "FIRST" value = var.first }
                      env { name = "SECOND" value = var.second }
                    }
                ''',
            }
        )
        graph = self.extract()
        value_node = "example_service.app.env.value"
        self.assertIn(("var.first", value_node, "reference"), self.edge_tuples(graph))
        self.assertIn(("var.second", value_node, "reference"), self.edge_tuples(graph))

    def test_provider_aliases_are_distinct(self) -> None:
        self.write_files(
            {
                "providers.tf": '''
                    variable "staging" { type = string }
                    variable "prod" { type = string }
                    provider "google" { alias = "staging" billing_project = var.staging }
                    provider "google" { alias = "prod" billing_project = var.prod }
                ''',
            }
        )
        graph = self.extract()
        self.assertIn("provider.google.staging", graph.nodes)
        self.assertIn("provider.google.prod", graph.nodes)
        self.assertIn(("var.staging", "provider.google.staging", "reference"), self.edge_tuples(graph))
        self.assertIn(("var.prod", "provider.google.prod", "reference"), self.edge_tuples(graph))

    def test_backend_and_required_provider_nodes(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    terraform {
                      required_version = ">= 1.5"
                      required_providers {
                        aws = { source = "hashicorp/aws" version = "~> 5.0" }
                      }
                      backend "s3" { bucket = "state" key = "app.tfstate" region = "us-east-1" }
                    }
                ''',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["terraform.backend.s3"].kind, "backend_config")
        self.assertEqual(graph.nodes["terraform.required_providers.aws"].kind, "provider_config")

    def test_local_and_remote_exec_provisioners_and_connection(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "command" { type = string }
                    resource "null_resource" "run" {
                      connection { type = "ssh" host = "127.0.0.1" user = "ubuntu" }
                      provisioner "local-exec" { command = var.command }
                      provisioner "remote-exec" { inline = [var.command] }
                    }
                ''',
            }
        )
        graph = self.extract()
        local_exec = "null_resource.run.provisioner.local-exec"
        remote_exec = "null_resource.run.provisioner.remote-exec"
        self.assertEqual(graph.nodes[local_exec].kind, "local_exec")
        self.assertEqual(graph.nodes[remote_exec].kind, "remote_exec")
        self.assertEqual(graph.nodes["null_resource.run.connection[0]"].kind, "connection")
        self.assertIn(("var.command", local_exec, "reference"), self.edge_tuples(graph))
        self.assertIn(("var.command", remote_exec, "reference"), self.edge_tuples(graph))

    def test_depends_on_uses_ordering_not_value_edges(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    resource "example_source" "ready" { value = "x" }
                    resource "example_target" "app" { depends_on = [example_source.ready] value = "fixed" }
                ''',
            }
        )
        graph = self.extract()
        depends = "example_target.app.depends_on"
        edges = self.edge_tuples(graph)
        self.assertIn(("example_source.ready", depends, "ordering"), edges)
        self.assertIn((depends, "example_target.app", "structural"), edges)
        self.assertNotIn(("example_source.ready", depends, "reference"), edges)

    def test_lifecycle_preconditions_and_postconditions(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "ok" { type = bool }
                    resource "example_item" "x" {
                      value = "x"
                      lifecycle {
                        prevent_destroy = true
                        precondition { condition = var.ok error_message = "not ok" }
                        postcondition { condition = self.value != "" error_message = "empty" }
                      }
                    }
                ''',
            }
        )
        graph = self.extract()
        lifecycle = "example_item.x.lifecycle[0]"
        self.assertEqual(graph.nodes[lifecycle].kind, "lifecycle")
        self.assertTrue(any(node.kind == "precondition" for node in graph.nodes.values()))
        self.assertTrue(any(node.kind == "postcondition" for node in graph.nodes.values()))

    def test_check_assert_import_moved_and_removed_blocks(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "ok" { type = bool }
                    check "health" { assert { condition = var.ok error_message = "bad" } }
                    import { to = example_item.current id = "id-1" }
                    moved { from = example_item.old to = example_item.current }
                    removed { from = example_item.retired lifecycle { destroy = false } }
                ''',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["check.health"].kind, "check")
        self.assertTrue(any(node.kind == "assert" for node in graph.nodes.values()))
        self.assertTrue(any(node.kind == "import" for node in graph.nodes.values()))
        self.assertTrue(any(node.kind == "moved" for node in graph.nodes.values()))
        self.assertTrue(any(node.kind == "removed" for node in graph.nodes.values()))

    def test_count_for_each_and_dynamic_block_references(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "count" { type = number }
                    variable "items" { type = map(string) }
                    resource "example_group" "items" {
                      count    = var.count
                      for_each = var.items
                      dynamic "setting" {
                        for_each = var.items
                        content { value = setting.value }
                      }
                    }
                ''',
            }
        )
        graph = self.extract()
        edges = self.edge_tuples(graph)
        self.assertIn(("var.count", "example_group.items.count", "reference"), edges)
        self.assertIn(("var.items", "example_group.items.for_each", "reference"), edges)
        self.assertTrue(any(node.kind == "dynamic" for node in graph.nodes.values()))

    def test_file_and_templatefile_nodes_and_argument_flow(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "name" { type = string }
                    locals {
                      raw      = file("${path.module}/input.json")
                      rendered = templatefile("${path.module}/x.tftpl", { name = var.name })
                    }
                ''',
            }
        )
        graph = self.extract()
        file_nodes = [node for node in graph.nodes.values() if node.kind == "file_input"]
        template_nodes = [node for node in graph.nodes.values() if node.kind == "templatefile"]
        self.assertEqual(len(file_nodes), 1)
        self.assertEqual(len(template_nodes), 1)
        self.assertIn((file_nodes[0].id, "local.raw", "file"), self.edge_tuples(graph))
        self.assertIn(("var.name", template_nodes[0].id, "template-argument"), self.edge_tuples(graph))
        self.assertIn((template_nodes[0].id, "local.rendered", "templatefile"), self.edge_tuples(graph))

    def test_template_file_data_source_rendered_flow(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "name" { type = string }
                    data "template_file" "config" {
                      template = "hello $${name}"
                      vars = { name = var.name }
                    }
                    output "rendered" { value = data.template_file.config.rendered }
                ''',
            }
        )
        graph = self.extract()
        rendered = "data.template_file.config.rendered"
        self.assertIn(("data.template_file.config.vars.name", rendered, "reference"), self.edge_tuples(graph))
        self.assertIn((rendered, "output.rendered", "reference"), self.edge_tuples(graph))

    def test_special_resource_attributes_are_classified(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "payload" { type = string }
                    resource "null_resource" "x" { triggers = { payload = var.payload } }
                    resource "aws_instance" "x" { user_data = var.payload }
                    resource "azurerm_linux_virtual_machine" "x" { custom_data = var.payload }
                ''',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["null_resource.x.triggers"].kind, "null_resource_triggers")
        self.assertEqual(graph.nodes["aws_instance.x.user_data"].kind, "user_data")
        self.assertEqual(graph.nodes["azurerm_linux_virtual_machine.x.custom_data"].kind, "custom_data")

    def test_self_reference_is_resolved_against_current_resource(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    resource "example_item" "x" {
                      value = "x"
                      lifecycle { postcondition { condition = self.value == "x" error_message = "bad" } }
                    }
                ''',
            }
        )
        graph = self.extract()
        self.assertIn("example_item.x.value", graph.nodes)

    def test_tf_json_configuration_is_parsed(self) -> None:
        self.write_json(
            "main.tf.json",
            {
                "variable": {"name": {"type": "string"}},
                "output": {"name": {"value": "${var.name}"}},
            },
        )
        graph = self.extract()
        self.assertIn("var.name", graph.nodes)
        self.assertIn(("var.name", "output.name", "reference"), self.edge_tuples(graph))

    def test_ephemeral_block_and_output_reference_are_modeled(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    ephemeral "random_password" "token" { length = 20 }
                    output "token_length" { value = length(ephemeral.random_password.token.result) }
                ''',
            }
        )
        graph = self.extract()
        self.assertEqual(graph.nodes["ephemeral.random_password.token"].kind, "ephemeral")
        self.assertIn(
            ("ephemeral.random_password.token.result", "output.token_length", "reference"),
            self.edge_tuples(graph),
        )

    def test_parse_errors_are_reported_without_aborting_other_files(self) -> None:
        self.write_files(
            {
                "bad.tf": 'resource "broken" "x" {',
                "good.tf": 'variable "ok" { type = string }',
            }
        )
        graph = self.extract()
        self.assertIn("var.ok", graph.nodes)
        self.assertEqual(len(graph.warnings), 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
