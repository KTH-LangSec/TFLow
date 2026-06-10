#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import sqlite3
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable, List, Optional, Set


DEFAULT_DATASET_PATH = Path("Default_path_to_dataset_folder")
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().with_name("results")
DEFAULT_TERRAFORM_TIMEOUT = 30
DEFAULT_WORKERS = 5


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
	parser = argparse.ArgumentParser(
		description=(
			"Extract each .tar.gz archive in dataset path, generate propagation graph with "
			"remote modules enabled, then clean up extracted directory."
		)
	)
	mode_group = parser.add_mutually_exclusive_group(required=True)
	mode_group.add_argument(
		"--app-id",
		help="Run only one app archive by ID (matches <id>.tar.gz or an archive starting with <id>)",
	)
	mode_group.add_argument(
		"--all",
		action="store_true",
		help="Run all .tar.gz files in the dataset path",
	)
	mode_group.add_argument(
		"--app-ids-file",
		type=Path,
		help="JSON file containing app IDs to process",
	)

	parser.add_argument(
		"--dataset-path",
		type=Path,
		default=DEFAULT_DATASET_PATH,
		help=f"Dataset folder containing .tar.gz configurations (default: {DEFAULT_DATASET_PATH})",
	)
	parser.add_argument(
		"--output-dir",
		type=Path,
		default=DEFAULT_OUTPUT_DIR,
		help=f"Directory for output graph JSON files (default: {DEFAULT_OUTPUT_DIR})",
	)
	parser.add_argument(
		"--db",
		type=Path,
		help="Path to TerraDS SQLite database used to resolve module paths",
	)
	parser.add_argument(
		"--skip-terraform-init",
		action="store_true",
		help="Skip running terraform init before graph generation",
	)
	parser.add_argument(
		"--keep-extracted",
		action="store_true",
		help="Keep extracted temp directories for debugging",
	)
	parser.add_argument(
		"--discard-per-app-outputs",
		action="store_true",
		help="Delete per-app graph/reachability outputs after processing (keeps summary.json)",
	)
	parser.add_argument(
		"--reachability-config",
		type=Path,
		default=Path(__file__).resolve().with_name("source-sink-pairs.jsonc"),
		help="Reachability source/sink pairs JSON (default: TFLow/source-sink-pairs.jsonc)",
	)
	parser.add_argument(
		"--resume-from-summary",
		type=Path,
		help="Resume by skipping app ids listed in summary.json produced by a prior --all run",
	)
	return parser.parse_args(argv)


def archive_id(archive_path: Path) -> str:
	name = archive_path.name
	if name.lower().endswith(".tar.gz"):
		return name[:-7]
	return archive_path.stem


def list_archive_files(dataset_path: Path) -> List[Path]:
	return sorted(path for path in dataset_path.iterdir() if path.is_file() and path.name.lower().endswith(".tar.gz"))


def load_app_ids_file(app_ids_path: Path) -> List[str]:
	if not app_ids_path.is_file():
		raise FileNotFoundError(f"App IDs file does not exist: {app_ids_path}")
	with app_ids_path.open("r", encoding="utf-8") as handle:
		payload = json.load(handle)
	if not isinstance(payload, list):
		raise ValueError(f"App IDs file must be a JSON list: {app_ids_path}")

	app_ids: List[str] = []
	seen: Set[str] = set()
	for entry in payload:
		candidate: Optional[str]
		if isinstance(entry, dict):
			value = entry.get("id")
			candidate = str(value) if value is not None else None
		elif isinstance(entry, (int, str)):
			candidate = str(entry)
		else:
			candidate = None

		if candidate is None or not candidate:
			continue
		if candidate in seen:
			continue
		seen.add(candidate)
		app_ids.append(candidate)

	if not app_ids:
		raise ValueError(f"No app IDs found in file: {app_ids_path}")
	return app_ids


def load_resume_summary(summary_path: Path) -> tuple[List[str], int, dict[str, dict], Optional[int]]:
	with summary_path.open("r", encoding="utf-8") as handle:
		payload = json.load(handle)

	processed_ids: List[str] = []
	seen: Set[str] = set()
	for item in payload.get("processed_app_ids", []):
		if item is None:
			continue
		item_id = str(item)
		if item_id in seen:
			continue
		seen.add(item_id)
		processed_ids.append(item_id)

	failures = int(payload.get("failed_apps", 0))
	try:
		total_apps = int(payload.get("total_apps", 0))
	except (TypeError, ValueError):
		total_apps = None
	if total_apps == 0:
		total_apps = None

	aggregate: dict[str, dict] = {}
	for entry in payload.get("subclasses", []):
		if not isinstance(entry, dict):
			continue
		entry_id = entry.get("id")
		if not entry_id:
			continue
		aggregate[str(entry_id)] = entry

	return processed_ids, failures, aggregate, total_apps


def find_archive_for_app_id(dataset_path: Path, app_id: str) -> Path:
	exact = dataset_path / f"{app_id}.tar.gz"
	if exact.is_file():
		return exact

	starts_with_matches = sorted(
		path
		for path in list_archive_files(dataset_path)
		if archive_id(path) == app_id or archive_id(path).startswith(f"{app_id}_")
	)
	if len(starts_with_matches) == 1:
		return starts_with_matches[0]
	if len(starts_with_matches) > 1:
		names = ", ".join(path.name for path in starts_with_matches)
		raise RuntimeError(f"Multiple .tar.gz files matched app ID '{app_id}': {names}")

	contains_matches = sorted(path for path in list_archive_files(dataset_path) if app_id in archive_id(path))
	if len(contains_matches) == 1:
		return contains_matches[0]
	if len(contains_matches) > 1:
		names = ", ".join(path.name for path in contains_matches)
		raise RuntimeError(f"Multiple .tar.gz files loosely matched app ID '{app_id}': {names}")

	raise FileNotFoundError(f"No .tar.gz file found for app ID '{app_id}' in {dataset_path}")


def extract_archive_to_dataset(archive_path: Path, dataset_path: Path) -> Path:
	temp_dir = Path(
		tempfile.mkdtemp(
			prefix=f"{archive_id(archive_path)}_extract_",
			dir=str(dataset_path),
		)
	)
	with tarfile.open(archive_path, "r:gz") as archive:
		for member in archive.getmembers():
			target_path = (temp_dir / member.name).resolve()
			if not str(target_path).startswith(str(temp_dir.resolve())):
				raise RuntimeError(f"Unsafe path in archive {archive_path.name}: {member.name}")
		archive.extractall(temp_dir)
	return temp_dir


def run_command(command: List[str], cwd: Path | None = None) -> None:
	subprocess.run(command, cwd=cwd, check=True)


def run_terraform_init(terraform_root: Path, timeout_sec: int) -> bool:
	terraform_bin = shutil.which("terraform")
	if terraform_bin is None:
		raise RuntimeError("terraform binary not found in PATH")

	command = [
		terraform_bin,
		f"-chdir={terraform_root}",
		"init",
		"-backend=false",
		"-input=false",
		"-no-color",
	]

	env = os.environ.copy()
	env.setdefault("TF_IN_AUTOMATION", "1")
	env.setdefault("TF_INPUT", "0")
	env.setdefault("GIT_TERMINAL_PROMPT", "0")
	env.setdefault("GIT_ASKPASS", "/bin/false")
	env.setdefault("SSH_ASKPASS", "/bin/false")

	try:
		subprocess.run(
			command,
			cwd=terraform_root,
			env=env,
			check=True,
			stdout=subprocess.PIPE,
			stderr=subprocess.PIPE,
			text=True,
			encoding="utf-8",
			errors="replace",
			timeout=timeout_sec,
		)
		return True
	except subprocess.TimeoutExpired:
		print(f"[warn] terraform init timed out in {terraform_root}")
		return False
	except subprocess.CalledProcessError as exc:
		print(f"[warn] terraform init failed in {terraform_root}: {exc}")
		return False
	finally:
		terraform_dir = terraform_root / ".terraform"
		if terraform_dir.exists():
			shutil.rmtree(terraform_dir, ignore_errors=True)


def detect_schema(db_path: Path) -> tuple[str, str]:
	conn = sqlite3.connect(str(db_path))
	try:
		cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
		tables = set(row[0] for row in cur.fetchall())
	finally:
		conn.close()

	if "Repository" in tables:
		repo_table = "Repository"
	elif "Repositories" in tables:
		repo_table = "Repositories"
	else:
		raise RuntimeError(f"Could not find Repository/Repositories table in {db_path}")

	if "Module" in tables:
		module_table = "Module"
	elif "Modules" in tables:
		module_table = "Modules"
	else:
		raise RuntimeError(f"Could not find Module/Modules table in {db_path}")

	return repo_table, module_table


def load_module_paths_for_repos(
	db_path: Path,
	module_table: str,
	repo_ids: Set[int],
) -> dict[int, List[str]]:
	if not repo_ids:
		return {}

	placeholders = ",".join("?" for _ in repo_ids)
	sql = (
		"SELECT RepositoryId, Path FROM {module_table} "
		"WHERE RepositoryId IN ({placeholders}) ORDER BY RepositoryId, Id"
	).format(module_table=module_table, placeholders=placeholders)

	results: dict[int, List[str]] = {}
	conn = sqlite3.connect(str(db_path))
	try:
		for repo_id, path in conn.execute(sql, tuple(sorted(repo_ids))):
			repo_key = int(repo_id)
			results.setdefault(repo_key, []).append(str(path or ""))
	finally:
		conn.close()

	return results


def normalize_module_relpath(path_value: str) -> Path:
	if not path_value or path_value in (".", "./"):
		return Path(".")
	return Path(path_value)


def detect_repo_root(extract_dir: Path, module_paths: Iterable[str]) -> Path:
	paths = [normalize_module_relpath(path) for path in module_paths]
	candidates = [extract_dir]
	for child in sorted(extract_dir.iterdir()):
		if child.is_dir():
			candidates.append(child)

	best = extract_dir
	best_score = -1
	for candidate in candidates:
		score = 0
		for rel in paths:
			if (candidate / rel).exists():
				score += 1
		if score > best_score:
			best = candidate
			best_score = score

	return best


def has_terraform_files(path: Path) -> bool:
	if not path.is_dir():
		return False
	for child in path.iterdir():
		if child.is_file() and (child.name.endswith(".tf") or child.name.endswith(".tf.json")):
			return True
	return False


def delete_path(path: Path) -> None:
	if path.is_symlink() or path.is_file():
		try:
			path.unlink()
		except FileNotFoundError:
			pass
	elif path.is_dir():
		shutil.rmtree(str(path), ignore_errors=True)


def group_modules_by_path(module_paths: List[str]) -> dict[str, List[str]]:
	grouped: dict[str, List[str]] = {}
	for module_path in module_paths:
		path_key = str(normalize_module_relpath(module_path))
		grouped.setdefault(path_key, []).append(module_path)
	return grouped


def per_app_output_paths(output_dir: Path, app_id: str) -> List[Path]:
	return [
		output_dir / f"{app_id}.graph.json",
		output_dir / f"{app_id}.graph.dot",
		output_dir / f"{app_id}.graph.reachability.json",
		output_dir / f"{app_id}.source-sink-counts.json",
	]


def discover_terraform_roots(base_directory: Path) -> List[Path]:
	roots: List[Path] = []
	for dirpath, dirnames, filenames in os.walk(base_directory):
		current = Path(dirpath)
		relative_parts = current.relative_to(base_directory).parts if current != base_directory else ()
		if any(part in {".terraform", "modules"} or part.startswith(".") for part in relative_parts):
			dirnames[:] = []
			continue

		dirnames[:] = [name for name in dirnames if name not in {".terraform", "modules"} and not name.startswith(".")]
		if any(name.endswith(".tf") for name in filenames):
			roots.append(current)

	return sorted(roots)


def maybe_run_terraform_init(
	root_directory: Path,
	module_paths: Optional[List[str]],
	skip: bool,
	terraform_timeout: int,
) -> None:
	if skip:
		print(f"[skip] terraform init for {root_directory}")
		return
	if not module_paths:
		raise RuntimeError("No module paths loaded from SQLite for this archive")

	repo_root = detect_repo_root(root_directory, module_paths)
	grouped = group_modules_by_path(module_paths)

	for path_key in sorted(grouped.keys()):
		module_dir = (repo_root / normalize_module_relpath(path_key)).resolve()
		if not module_dir.exists():
			print(f"[skip] module path missing: {module_dir}")
			continue
		if not has_terraform_files(module_dir):
			print(f"[skip] no terraform files in: {module_dir}")
			continue

		print(f"[run] terraform init in {module_dir}")
		delete_path(module_dir / ".terraform")
		run_terraform_init(module_dir, terraform_timeout)


def run_propagation_extractor(
	root_directory: Path,
	output_path: Path,
	reachability_config: Path | None,
	reachability_output: Path | None,
) -> None:
	script_path = Path(__file__).resolve().with_name("TFLow.py")
	print(f"[run] graph extractor for {root_directory} -> {output_path}")
	command = [
		sys.executable,
		str(script_path),
		"--generate",
		"--include-remote-modules",
		str(root_directory),
		"-o",
		str(output_path),
	]
	if reachability_config is not None:
		command.extend(["--reachability-config", str(reachability_config)])
	if reachability_output is not None:
		command.extend(["--reachability-output", str(reachability_output)])
	run_command(command)


def load_reachability_counts(summary_path: Path, app_id: str) -> dict:
	with summary_path.open("r", encoding="utf-8") as handle:
		payload = json.load(handle)

	subclasses = payload.get("subclasses", [])
	per_subclass = []
	total_sources = 0
	total_sinks = 0
	for entry in subclasses:
		source_count = int(entry.get("source_node_count", 0))
		sink_count = int(entry.get("sink_node_count", 0))
		reachable_counts = entry.get("reachable_path_count_by_kind", {})
		if not isinstance(reachable_counts, dict):
			reachable_counts = {}
		source_reachable = reachable_counts.get("source", {}) if isinstance(reachable_counts.get("source", {}), dict) else {}
		sink_reachable = reachable_counts.get("sink", {}) if isinstance(reachable_counts.get("sink", {}), dict) else {}
		per_subclass.append(
			{
				"id": entry.get("id"),
				"source_node_count": source_count,
				"sink_node_count": sink_count,
				"reachable": bool(entry.get("reachable", False)),
				"path_count": int(entry.get("path_count", 0)),
				"reachable_path_count_by_kind": {
					"source": {str(k): int(v) for k, v in source_reachable.items()},
					"sink": {str(k): int(v) for k, v in sink_reachable.items()},
				},
			}
		)
		total_sources += source_count
		total_sinks += sink_count

	return {
		"app_id": app_id,
		"reachability_summary": str(summary_path),
		"totals": {
			"source_node_count": total_sources,
			"sink_node_count": total_sinks,
		},
		"subclasses": per_subclass,
	}


def update_aggregate_summary(aggregate: dict, counts: dict) -> None:
	for entry in counts.get("subclasses", []):
		subclass_id = entry.get("id")
		if not subclass_id:
			continue
		bucket = aggregate.setdefault(
			subclass_id,
			{
				"id": subclass_id,
				"reachable_app_count": 0,
				"total_path_count": 0,
				"total_source_node_count": 0,
				"total_sink_node_count": 0,
			},
		)
		bucket["total_path_count"] += int(entry.get("path_count", 0))
		bucket["total_source_node_count"] += int(entry.get("source_node_count", 0))
		bucket["total_sink_node_count"] += int(entry.get("sink_node_count", 0))
		reachable_counts = entry.get("reachable_path_count_by_kind", {})
		if isinstance(reachable_counts, dict):
			source_counts = reachable_counts.get("source", {}) if isinstance(reachable_counts.get("source", {}), dict) else {}
			sink_counts = reachable_counts.get("sink", {}) if isinstance(reachable_counts.get("sink", {}), dict) else {}
			reachable_bucket = bucket.setdefault("reachable_path_count_by_kind", {"source": {}, "sink": {}})
			for kind_key, kind_count in source_counts.items():
				reachable_bucket["source"][kind_key] = reachable_bucket["source"].get(kind_key, 0) + int(kind_count)
			for kind_key, kind_count in sink_counts.items():
				reachable_bucket["sink"][kind_key] = reachable_bucket["sink"].get(kind_key, 0) + int(kind_count)
		if entry.get("reachable"):
			bucket["reachable_app_count"] += 1


def process_archive(
	archive_path: Path,
	dataset_path: Path,
	output_dir: Path,
	skip_terraform_init: bool,
	keep_extracted: bool,
	reachability_config: Path | None,
	module_paths_by_repo: Optional[dict[int, List[str]]],
	terra_timeout: int,
) -> Path:
	app_id = archive_id(archive_path)
	try:
		repo_id = int(app_id)
	except ValueError as exc:
		raise RuntimeError(f"Archive id '{app_id}' is not a numeric repository id") from exc

	module_paths = None
	if not skip_terraform_init:
		if module_paths_by_repo is None:
			raise RuntimeError("Module paths lookup not available; set --db or use --skip-terraform-init")
		module_paths = module_paths_by_repo.get(repo_id)
		if not module_paths:
			raise RuntimeError(f"No module paths found in SQLite for repository id {repo_id}")

	extracted_dir = extract_archive_to_dataset(archive_path, dataset_path)
	output_path = output_dir / f"{app_id}.graph.json"
	reachability_output = output_path.with_suffix(".reachability.json") if reachability_config else None

	print(f"[info] processing {archive_path.name}")
	try:
		maybe_run_terraform_init(extracted_dir, module_paths, skip_terraform_init, terra_timeout)
		run_propagation_extractor(extracted_dir, output_path, reachability_config, reachability_output)
		if reachability_output is not None and reachability_output.is_file():
			counts = load_reachability_counts(reachability_output, app_id)
			counts_path = output_dir / f"{app_id}.source-sink-counts.json"
			with counts_path.open("w", encoding="utf-8") as handle:
				json.dump(counts, handle, indent=2, sort_keys=False)
		return output_path
	finally:
		if keep_extracted:
			print(f"[keep] extracted directory kept: {extracted_dir}")
		else:
			shutil.rmtree(extracted_dir, ignore_errors=True)
			print(f"[clean] removed extracted directory: {extracted_dir}")


def resolve_targets(args: argparse.Namespace) -> Iterable[Path]:
	dataset_path = args.dataset_path.resolve()
	if not dataset_path.is_dir():
		raise NotADirectoryError(f"Dataset path does not exist or is not a directory: {dataset_path}")

	if args.all:
		archives = list_archive_files(dataset_path)
		if not archives:
			raise FileNotFoundError(f"No .tar.gz files found in dataset path: {dataset_path}")
		return archives

	if args.app_ids_file:
		app_ids = load_app_ids_file(args.app_ids_file)
		return [find_archive_for_app_id(dataset_path, app_id) for app_id in app_ids]

	return [find_archive_for_app_id(dataset_path, args.app_id)]


def main(argv: List[str] | None = None) -> int:
	args = parse_args(argv)
	dataset_path = args.dataset_path.resolve()
	output_dir = args.output_dir.resolve()
	output_dir.mkdir(parents=True, exist_ok=True)

	try:
		targets = list(resolve_targets(args))
	except Exception as exc:
		print(f"[error] {exc}", file=sys.stderr)
		return 2

	resume_processed_ids: List[str] = []
	resume_failures = 0
	resume_aggregate: dict[str, dict] = {}
	resume_total_apps: Optional[int] = None
	if args.resume_from_summary:
		try:
			(
				resume_processed_ids,
				resume_failures,
				resume_aggregate,
				resume_total_apps,
			) = load_resume_summary(args.resume_from_summary)
		except Exception as exc:
			print(f"[error] failed to read resume summary: {exc}", file=sys.stderr)
			return 2

		if resume_processed_ids:
			targets = [path for path in targets if archive_id(path) not in set(resume_processed_ids)]
			print(f"[info] resume: skipping {len(resume_processed_ids)} processed app id(s)")

	print(f"[info] dataset path: {dataset_path}")
	print(f"[info] output dir:   {output_dir}")
	print(f"[info] targets:      {len(targets)} archive file(s)")

	module_paths_by_repo: Optional[dict[int, List[str]]] = None
	if not args.skip_terraform_init:
		if args.db is None:
			print("[error] --db is required unless --skip-terraform-init is set", file=sys.stderr)
			return 2
		try:
			repo_ids = {int(archive_id(path)) for path in targets}
		except ValueError as exc:
			print(f"[error] Archive filename is not numeric: {exc}", file=sys.stderr)
			return 2

		_, module_table = detect_schema(args.db)
		module_paths_by_repo = load_module_paths_for_repos(args.db, module_table, repo_ids)
		missing = sorted(repo_id for repo_id in repo_ids if repo_id not in module_paths_by_repo)
		if missing:
			print(f"[error] Missing module paths in SQLite for repo id(s): {missing}", file=sys.stderr)
			return 2

	failures = resume_failures
	aggregate: dict[str, dict] = dict(resume_aggregate)
	processed_app_ids: List[str] = list(resume_processed_ids)
	processed = len(processed_app_ids)
	if resume_total_apps is not None:
		total_apps_for_summary = resume_total_apps
	else:
		total_apps_for_summary = len(targets) + processed
	with ThreadPoolExecutor(max_workers=DEFAULT_WORKERS) as executor:
		future_map = {
			executor.submit(
				process_archive,
				archive_path=archive_path,
				dataset_path=dataset_path,
				output_dir=output_dir,
				skip_terraform_init=args.skip_terraform_init,
				keep_extracted=args.keep_extracted,
				reachability_config=args.reachability_config if args.reachability_config else None,
				module_paths_by_repo=module_paths_by_repo,
				terra_timeout=DEFAULT_TERRAFORM_TIMEOUT,
			): archive_path
			for archive_path in targets
		}
		for future in as_completed(future_map):
			archive_path = future_map[future]
			try:
				graph_output = future.result()
				print(f"[ok] graph generated: {graph_output}")
				if args.reachability_config and (args.all or args.app_ids_file):
					counts_path = output_dir / f"{archive_id(archive_path)}.source-sink-counts.json"
					if counts_path.is_file():
						with counts_path.open("r", encoding="utf-8") as handle:
							counts_payload = json.load(handle)
						update_aggregate_summary(aggregate, counts_payload)
				if args.discard_per_app_outputs:
					for path in per_app_output_paths(output_dir, archive_id(archive_path)):
						delete_path(path)
			except Exception as exc:
				failures += 1
				print(f"[error] failed for {archive_path.name}: {exc}", file=sys.stderr)
			finally:
				processed += 1
				processed_app_ids.append(archive_id(archive_path))
				print(f"[info] progress: {processed}/{len(targets)} apps processed")
				if args.reachability_config and (args.all or args.app_ids_file):
					summary_path = output_dir / "summary.json"
					summary_payload = {
						"total_apps": total_apps_for_summary,
						"processed_apps": processed,
						"processed_app_ids": processed_app_ids,
						"failed_apps": failures,
						"subclasses": list(aggregate.values()),
					}
					with summary_path.open("w", encoding="utf-8") as handle:
						json.dump(summary_payload, handle, indent=2, sort_keys=False)
					print(f"[ok] wrote aggregated summary: {summary_path}")

	if failures:
		print(f"[done] completed with {failures} failure(s)", file=sys.stderr)
		return 1

	print("[done] all graphs generated successfully")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
