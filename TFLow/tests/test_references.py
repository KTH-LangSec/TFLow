from __future__ import annotations

from pathlib import Path

from helpers import TerraformTestCase
from pg_extractor.extractor import (
    _canonicalize_reference,
    expression_contains_template_or_file,
    extract_string_references,
    is_remote_source,
    normalize_declared_type,
    normalize_hcl_string,
    pseudo_source_node_name,
    resolve_module_source,
)


class ReferenceExtractionTests(TerraformTestCase):
    def test_simple_variable_and_local_references(self) -> None:
        refs = extract_string_references("${upper(var.name)}-${local.prefix}")
        self.assertEqual(refs, {"var.name", "local.prefix"})

    def test_variable_object_traversal_maps_to_declaration(self) -> None:
        self.assertEqual(extract_string_references("${var.settings.region}"), {"var.settings"})

    def test_map_and_list_indices_map_to_declaration(self) -> None:
        refs = extract_string_references('${var.map["key"]}-${local.items[count.index]}')
        self.assertEqual(refs, {"var.map", "local.items", "count.index"})

    def test_indexed_resource_preserves_output_attribute(self) -> None:
        refs = extract_string_references('${google_service_account.app["staging"].email}')
        self.assertEqual(refs, {"google_service_account.app.email"})

    def test_numeric_resource_index_preserves_output_attribute(self) -> None:
        refs = extract_string_references("${aws_instance.web[0].private_ip}")
        self.assertEqual(refs, {"aws_instance.web.private_ip"})

    def test_modern_and_legacy_splats_are_normalized(self) -> None:
        modern = extract_string_references("${aws_instance.web[*].id}")
        legacy = extract_string_references("${aws_instance.web.*.id}")
        self.assertEqual(modern, {"aws_instance.web.id"})
        self.assertEqual(legacy, {"aws_instance.web.id"})

    def test_indexed_module_output_maps_to_public_output(self) -> None:
        refs = extract_string_references('${module.worker["blue"].result.token}')
        self.assertEqual(refs, {"module.worker.result"})

    def test_data_and_ephemeral_output_references(self) -> None:
        refs = extract_string_references(
            '${data.aws_ssm_parameter.secret[0].value}-${ephemeral.random_password.token.result}'
        )
        self.assertEqual(
            refs,
            {"data.aws_ssm_parameter.secret.value", "ephemeral.random_password.token.result"},
        )

    def test_for_expression_and_conditional_references(self) -> None:
        refs = extract_string_references(
            '${var.enabled ? [for item in var.items : local.prefix] : data.http.fallback.body}'
        )
        self.assertEqual(
            refs,
            {"var.enabled", "var.items", "local.prefix", "data.http.fallback.body"},
        )

    def test_built_in_context_references(self) -> None:
        refs = extract_string_references("${path.module}/${terraform.workspace}/${each.value}/${count.index}")
        self.assertEqual(refs, {"path.module", "terraform.workspace", "each.value", "count.index"})

    def test_file_like_literal_is_not_a_resource_reference(self) -> None:
        self.assertEqual(extract_string_references("scripts/bootstrap.sh"), set())

    def test_function_detection(self) -> None:
        self.assertTrue(expression_contains_template_or_file('${templatefile("x.tftpl", {})}'))
        self.assertTrue(expression_contains_template_or_file('${jsondecode(file("x.json"))}'))
        self.assertFalse(expression_contains_template_or_file("${upper(var.name)}"))

    def test_reference_canonicalization(self) -> None:
        self.assertEqual(_canonicalize_reference('module.x[0].out.field'), "module.x.out")
        self.assertEqual(_canonicalize_reference('aws_x.y["k"].arn'), "aws_x.y.arn")

    def test_remote_source_classification(self) -> None:
        self.assertTrue(is_remote_source("hashicorp/consul/aws"))
        self.assertTrue(is_remote_source("git::https://example.test/repo.git"))
        self.assertFalse(is_remote_source("./modules/child"))
        self.assertFalse(is_remote_source("../shared"))

    def test_local_module_source_resolution(self) -> None:
        child = self.root / "child"
        child.mkdir()
        self.assertEqual(resolve_module_source("./child", self.root, self.root), child.resolve())
        self.assertIsNone(resolve_module_source("hashicorp/consul/aws", self.root, self.root))

    def test_string_and_type_normalization(self) -> None:
        self.assertEqual(normalize_hcl_string('"value"'), "value")
        self.assertEqual(normalize_declared_type("${string}"), "string")
        self.assertIn("object", normalize_declared_type({"object": {"name": "string"}}) or "")

    def test_pseudo_source_ids_are_stable_and_expression_specific(self) -> None:
        first = pseudo_source_node_name("module.x", "file", '${file("a")}' )
        second = pseudo_source_node_name("module.x", "file", '${file("a")}' )
        third = pseudo_source_node_name("module.x", "file", '${file("b")}' )
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)


if __name__ == "__main__":
    import unittest

    unittest.main()
