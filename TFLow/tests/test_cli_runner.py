from __future__ import annotations

import contextlib
import io
import json
from unittest import mock

from helpers import TerraformTestCase
import propagation_graph_extractor as cli
import runner


class CliAndRunnerTests(TerraformTestCase):
    def test_root_discovery_supports_tf_and_tf_json_and_skips_internal_directories(self) -> None:
        self.write_files(
            {
                "a/main.tf": 'variable "x" { type = string }',
                "modules/ignored/main.tf": 'variable "x" { type = string }',
                ".hidden/main.tf": 'variable "x" { type = string }',
            }
        )
        self.write_json("b/main.tf.json", {"variable": {"y": {"type": "string"}}})
        roots = {path.relative_to(self.root).as_posix() for path in cli._discover_terraform_roots(self.root)}
        self.assertEqual(roots, {"a", "b"})

    def test_root_namespace_is_stable_for_root_and_nested_directories(self) -> None:
        self.assertEqual(cli._root_namespace(self.root, self.root), self.root.name)
        self.assertEqual(cli._root_namespace(self.root, self.root / "a" / "b"), "a.b")

    def test_generate_cli_writes_json_dot_and_reachability(self) -> None:
        self.write_files(
            {
                "main.tf": 'variable "x" { type = string } output "x" { value = var.x }',
                "pairs.jsonc": '''
                    { "subclasses": [{"id":"x", "sources":[{"kind":"variable"}], "sinks":[{"kind":"output"}]}] }
                ''',
            }
        )
        output = self.root / "graph.json"
        reachability = self.root / "reachability.json"
        code = cli.main(
            [
                "--generate",
                str(self.root),
                "-o",
                str(output),
                "--reachability-config",
                str(self.root / "pairs.jsonc"),
                "--reachability-output",
                str(reachability),
            ]
        )
        self.assertEqual(code, 0)
        self.assertTrue(output.is_file())
        self.assertTrue(output.with_suffix(".dot").is_file())
        self.assertEqual(json.loads(reachability.read_text())["subclasses"][0]["path_count"], 1)

    def test_query_cli_returns_success_and_failure_status(self) -> None:
        graph = self.root / "graph.json"
        graph.write_text(
            json.dumps(
                {
                    "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
                    "edges": [{"source": "a", "target": "b", "kind": "reference"}],
                }
            ),
            encoding="utf-8",
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--query", "--graph", str(graph), "--source", "a", "--sink", "b"]), 0)
            self.assertEqual(cli.main(["--query", "--graph", str(graph), "--source", "a", "--sink", "c"]), 1)

    def test_query_cli_excludes_ordering_and_structural_edges(self) -> None:
        graph = self.root / "graph.json"
        graph.write_text(
            json.dumps(
                {
                    "nodes": [{"id": value} for value in ("source", "depends", "sink")],
                    "edges": [
                        {"source": "source", "target": "depends", "kind": "ordering"},
                        {"source": "depends", "target": "sink", "kind": "structural"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(
                ["--query", "--graph", str(graph), "--source", "source", "--sink", "sink"]
            )
        self.assertEqual(code, 1)

    def test_paths_cli_prints_paths_through_selected_node(self) -> None:
        graph = self.root / "graph.json"
        graph.write_text(
            json.dumps(
                {
                    "nodes": [{"id": value} for value in ("a", "b", "c")],
                    "edges": [
                        {"source": "a", "target": "b", "kind": "reference"},
                        {"source": "b", "target": "c", "kind": "reference"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(["--paths", "--graph", str(graph), "--node", "b"])
        self.assertEqual(code, 0)
        self.assertIn("a -> b -> c", output.getvalue())

    def test_multiple_roots_are_namespaced_without_node_collision(self) -> None:
        self.write_files(
            {
                "one/main.tf": 'variable "x" { type = string }',
                "two/main.tf": 'variable "x" { type = string }',
            }
        )
        output = self.root / "graph.json"
        self.assertEqual(cli.main(["--generate", str(self.root), "-o", str(output)]), 0)
        node_ids = {node["id"] for node in json.loads(output.read_text())["nodes"]}
        self.assertIn("one::var.x", node_ids)
        self.assertIn("two::var.x", node_ids)

    def test_runner_terraform_init_preserves_manifest_for_extractor(self) -> None:
        terraform_dir = self.root / ".terraform" / "modules"
        terraform_dir.mkdir(parents=True)
        manifest = terraform_dir / "modules.json"
        manifest.write_text('{"Modules": []}', encoding="utf-8")
        completed = mock.Mock(returncode=0)
        with mock.patch.object(runner.shutil, "which", return_value="/usr/bin/terraform"), mock.patch.object(
            runner.subprocess, "run", return_value=completed
        ):
            self.assertTrue(runner.run_terraform_init(self.root, 30))
        self.assertTrue(manifest.is_file())

    def test_runner_discovers_tf_json_roots(self) -> None:
        self.write_json("json-root/main.tf.json", {"variable": {"x": {"type": "string"}}})
        roots = runner.discover_terraform_roots(self.root)
        self.assertEqual(roots, [self.root / "json-root"])

    def test_reachability_counts_and_aggregation(self) -> None:
        path = self.root / "reachability.json"
        path.write_text(
            json.dumps(
                {
                    "subclasses": [
                        {
                            "id": "2.1",
                            "source_node_count": 2,
                            "sink_node_count": 3,
                            "reachable": True,
                            "path_count": 4,
                            "reachable_path_count_by_kind": {
                                "source": {"variable": 4},
                                "sink": {"attribute": 4},
                            },
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        counts = runner.load_reachability_counts(path, "app")
        aggregate: dict = {}
        runner.update_aggregate_summary(aggregate, counts)
        self.assertEqual(aggregate["2.1"]["total_path_count"], 4)
        self.assertEqual(aggregate["2.1"]["reachable_app_count"], 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
