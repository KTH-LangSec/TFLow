from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from helpers import TerraformTestCase
from pg_extractor import TerraformGraphExtractor


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "valid-root"


class TerraformValidatedFixtureTests(TerraformTestCase):
    def test_fixture_extracts_expected_cross_module_flow(self) -> None:
        graph = TerraformGraphExtractor(FIXTURE).extract()
        edge_kinds = {"reference", "module-input", "module-output"}
        self.assertTrue(self.has_path(graph, "var.input", "output.value", edge_kinds))

    def test_fixture_keeps_depends_on_out_of_value_flow(self) -> None:
        graph = TerraformGraphExtractor(FIXTURE).extract()
        value_edge_kinds = {"reference", "module-input", "module-output"}
        self.assertFalse(
            self.has_path(
                graph,
                "var.input",
                "terraform_data.ordered",
                value_edge_kinds,
            )
        )

    def test_fixture_is_accepted_by_terraform_validate(self) -> None:
        terraform = shutil.which("terraform")
        if terraform is None:
            self.skipTest("terraform executable is not installed")
        validation_root = self.root / "fixture"
        shutil.copytree(FIXTURE, validation_root)
        initialized = subprocess.run(
            [
                terraform,
                f"-chdir={validation_root}",
                "init",
                "-backend=false",
                "-input=false",
                "-no-color",
            ],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        completed = subprocess.run(
            [terraform, f"-chdir={validation_root}", "validate", "-no-color"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)


if __name__ == "__main__":
    import unittest

    unittest.main()
