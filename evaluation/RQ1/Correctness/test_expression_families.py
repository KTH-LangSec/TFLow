from __future__ import annotations

from helpers import TerraformTestCase
from pg_extractor.extractor import extract_string_references


# The complete core function registry in Terraform v1.15.8.  TFlow does not
# evaluate these functions; its contract is to preserve references appearing
# in their arguments.  Provider-defined functions are intentionally excluded
# because they are loaded dynamically and use the same call-expression syntax.
TERRAFORM_1_15_CORE_FUNCTIONS = (
    "abs",
    "abspath",
    "alltrue",
    "anytrue",
    "base64decode",
    "base64encode",
    "base64gzip",
    "base64sha256",
    "base64sha512",
    "basename",
    "bcrypt",
    "can",
    "ceil",
    "chomp",
    "chunklist",
    "cidrhost",
    "cidrnetmask",
    "cidrsubnet",
    "cidrsubnets",
    "coalesce",
    "coalescelist",
    "compact",
    "concat",
    "contains",
    "convert",
    "csvdecode",
    "dirname",
    "distinct",
    "element",
    "endswith",
    "ephemeralasnull",
    "file",
    "filebase64",
    "filebase64sha256",
    "filebase64sha512",
    "fileexists",
    "filemd5",
    "fileset",
    "filesha1",
    "filesha256",
    "filesha512",
    "flatten",
    "floor",
    "format",
    "formatdate",
    "formatlist",
    "indent",
    "index",
    "issensitive",
    "join",
    "jsondecode",
    "jsonencode",
    "keys",
    "length",
    "list",
    "log",
    "lookup",
    "lower",
    "map",
    "matchkeys",
    "max",
    "md5",
    "merge",
    "min",
    "nonsensitive",
    "one",
    "parseint",
    "pathexpand",
    "plantimestamp",
    "pow",
    "range",
    "regex",
    "regexall",
    "replace",
    "reverse",
    "rsadecrypt",
    "sensitive",
    "setintersection",
    "setproduct",
    "setsubtract",
    "setunion",
    "sha1",
    "sha256",
    "sha512",
    "signum",
    "slice",
    "sort",
    "split",
    "startswith",
    "strcontains",
    "strrev",
    "substr",
    "sum",
    "templatefile",
    "templatestring",
    "textdecodebase64",
    "textencodebase64",
    "timeadd",
    "timecmp",
    "timestamp",
    "title",
    "tobool",
    "tolist",
    "tomap",
    "tonumber",
    "toset",
    "tostring",
    "transpose",
    "trim",
    "trimprefix",
    "trimspace",
    "trimsuffix",
    "try",
    "upper",
    "urlencode",
    "uuid",
    "uuidv5",
    "values",
    "yamldecode",
    "yamlencode",
    "zipmap",
)


class TerraformExpressionFamilyTests(TerraformTestCase):
    def assert_flows_from_input(self, expression: str) -> None:
        self.write_files(
            {
                "main.tf": f'''
                    variable "input" {{ type = string }}
                    locals {{ result = {expression} }}
                ''',
            }
        )
        self.assertIn(("var.input", "local.result", "reference"), self.edge_tuples(self.extract()))

    def test_arithmetic_comparison_and_logical_operators(self) -> None:
        refs = extract_string_references("${(length(var.input) + 1 > 2) && var.input != \"blocked\"}")
        self.assertEqual(refs, {"var.input"})

    def test_quoted_template_and_heredoc_interpolation(self) -> None:
        self.write_files(
            {
                "main.tf": '''
                    variable "input" { type = string }
                    locals {
                      quoted = "prefix-${var.input}"
                      heredoc = <<-EOT
                        value=${var.input}
                      EOT
                    }
                ''',
            }
        )
        edges = self.edge_tuples(self.extract())
        self.assertIn(("var.input", "local.quoted", "reference"), edges)
        self.assertIn(("var.input", "local.heredoc", "reference"), edges)

    def test_collection_construction_and_indexing(self) -> None:
        self.assert_flows_from_input('[var.input, { value = var.input }][0]')

    def test_list_and_object_for_expressions(self) -> None:
        self.assert_flows_from_input('[for value in [var.input] : upper(value)]')

    def test_conditional_expression(self) -> None:
        self.assert_flows_from_input('var.input != "" ? var.input : "fallback"')

    def test_string_collection_and_conversion_functions(self) -> None:
        expressions = [
            "upper(var.input)",
            "join(\",\", compact([var.input]))",
            "tostring(var.input)",
            "jsonencode({ value = var.input })",
            "base64encode(var.input)",
        ]
        for expression in expressions:
            with self.subTest(expression=expression):
                self.assertEqual(extract_string_references("${" + expression + "}"), {"var.input"})

    def test_error_handling_and_sensitivity_functions(self) -> None:
        expressions = [
            "try(var.input, \"fallback\")",
            "can(regex(\"x\", var.input))",
            "sensitive(var.input)",
            "nonsensitive(var.input)",
            "ephemeralasnull(var.input)",
        ]
        for expression in expressions:
            with self.subTest(expression=expression):
                self.assertEqual(extract_string_references("${" + expression + "}"), {"var.input"})

    def test_numeric_network_date_and_hash_functions(self) -> None:
        expressions = [
            "parseint(var.input, 10)",
            "cidrhost(var.input, 1)",
            "timeadd(var.input, \"1h\")",
            "sha256(var.input)",
            "uuidv5(\"dns\", var.input)",
        ]
        for expression in expressions:
            with self.subTest(expression=expression):
                self.assertEqual(extract_string_references("${" + expression + "}"), {"var.input"})

    def test_chained_nested_functions_do_not_break_reference_flow(self) -> None:
        self.assert_flows_from_input('trimspace(lower(coalesce(var.input, "fallback")))')

    def test_every_terraform_1_15_core_function_preserves_argument_references(self) -> None:
        assignments = "\n".join(
            f"f_{index} = {function_name}(var.input)"
            for index, function_name in enumerate(TERRAFORM_1_15_CORE_FUNCTIONS)
        )
        self.write_files(
            {
                "main.tf": f'''\
                    variable "input" {{ type = string }}
                    locals {{
                      {assignments}
                    }}
                ''',
            }
        )
        edges = self.edge_tuples(self.extract())
        self.assertEqual(len(TERRAFORM_1_15_CORE_FUNCTIONS), 121)
        for index, function_name in enumerate(TERRAFORM_1_15_CORE_FUNCTIONS):
            with self.subTest(function=function_name):
                self.assertIn(("var.input", f"local.f_{index}", "reference"), edges)


if __name__ == "__main__":
    import unittest

    unittest.main()
