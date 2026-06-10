#!/usr/bin/env python3

import argparse
import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple


@dataclass
class SchemaInfo:
    repo_table: str
    module_table: str
    resource_table: Optional[str]


@dataclass
class ModuleWork:
    module_id: int
    path: str
    remote_call_count: int
    total_call_count: int


@dataclass
class RepoWork:
    repo_id: int
    name: str
    full_name: str
    modules: List[ModuleWork] = field(default_factory=list)


@dataclass
class ModuleResult:
    module_id: int
    repo_id: int
    path: str
    status: str
    remote_call_count: int
    total_call_count: int
    command: Optional[List[str]] = None
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duration_sec: float = 0.0
    note: str = ""


@dataclass
class RepoResult:
    repo_id: int
    full_name: str
    archive_in: Optional[str]
    archive_out: Optional[str]
    status: str
    repo_root: Optional[str] = None
    attempted_modules: int = 0
    succeeded_modules: int = 0
    failed_modules: int = 0
    skipped_modules: int = 0
    duration_sec: float = 0.0
    note: str = ""
    modules: List[ModuleResult] = field(default_factory=list)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Extract TerraDS repository archives, run Terraform for each module, "
            "keep repositories with at least one successful module, repack them, "
            "and write a filtered SQLite database."
        )
    )
    parser.add_argument("--db", required=True, help="Path to the input dataset.sqlite")
    parser.add_argument(
        "--repo-id",
        type=int,
        default=None,
        help="Repository ID to inspect in --module-calls-only mode",
    )
    parser.add_argument(
        "--module-calls-only",
        action="store_true",
        help="Print module calls for one repository and exit without running Terraform",
    )
    parser.add_argument(
        "--output-db",
        default=None,
        help="Path to the filtered output SQLite database. Default: <input>.materialized.sqlite",
    )
    parser.add_argument(
        "--archives-dir",
        default=None,
        help="Directory containing repository .tar.gz files",
    )
    parser.add_argument(
        "--output-dir",
        default="with-modules",
        help="Directory for rewritten repository archives",
    )
    parser.add_argument(
        "--archive-template",
        default="auto",
        help=(
            "Archive filename template. Placeholders: "
            "{id}, {name}, {full_name}, {full_name_safe}. "
            "Example: '{id}.tar.gz'. Default: auto"
        ),
    )
    parser.add_argument(
        "--terraform-bin",
        default="terraform",
        help="Terraform executable",
    )
    parser.add_argument(
        "--terraform-command",
        choices=("get", "init"),
        default="init",
        help="Run 'terraform init -backend=false -input=false' or 'terraform get'",
    )
    parser.add_argument(
        "--terraform-timeout",
        type=int,
        default=30,
        help="Timeout per module in seconds",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of repositories to process in parallel",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Optional parent directory for temporary extraction workspaces",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only the first N repositories",
    )
    parser.add_argument(
        "--repo-ids",
        nargs="*",
        type=int,
        default=None,
        help="Only process these repository IDs",
    )
    parser.add_argument(
        "--start-repo-id",
        type=int,
        default=None,
        help="Only process repositories with Id >= this value",
    )
    parser.add_argument(
        "--end-repo-id",
        type=int,
        default=None,
        help="Only process repositories with Id <= this value",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing output archives and output database",
    )
    parser.add_argument(
        "--keep-workdir",
        action="store_true",
        help="Keep extracted temporary repositories",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve work and print what would be done without extracting or running Terraform",
    )
    parser.add_argument(
        "--log-dir",
        default="logs",
        help="Directory for CSV/JSONL logs",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print stdout/stderr for module failures",
    )
    return parser.parse_args()


def ensure_tool_exists(tool: str) -> None:
    if shutil.which(tool) is None:
        raise SystemExit("Required executable not found on PATH: {}".format(tool))


def sanitize_for_filename(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in value)


def parse_module_calls(raw: Optional[str]) -> List[dict]:
    if raw is None:
        return []
    text = raw.strip()
    if not text or text == "null":
        return []
    try:
        value = json.loads(text)
    except Exception:
        return []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def is_local_module_source(source: str) -> bool:
    if not source:
        return True
    lower = source.lower()
    if lower.startswith("./") or lower.startswith("../") or lower.startswith("/") or lower.startswith("file://"):
        return True
    if len(source) >= 3 and source[1:3] == ":\\":
        return True
    return False


def detect_schema(db_path: Path) -> SchemaInfo:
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
        raise SystemExit("Could not find Repository/Repositories table in {}".format(db_path))

    if "Module" in tables:
        module_table = "Module"
    elif "Modules" in tables:
        module_table = "Modules"
    else:
        raise SystemExit("Could not find Module/Modules table in {}".format(db_path))

    if "Resource" in tables:
        resource_table = "Resource"
    elif "Resources" in tables:
        resource_table = "Resources"
    else:
        resource_table = None

    return SchemaInfo(
        repo_table=repo_table,
        module_table=module_table,
        resource_table=resource_table,
    )


def load_repos(db_path: Path, schema: SchemaInfo) -> List[RepoWork]:
    sql = """
        SELECT
            r.Id,
            r.Name,
            r.FullName,
            m.Id,
            m.Path,
            m.ModuleCalls
        FROM {repo_table} r
        JOIN {module_table} m ON m.RepositoryId = r.Id
        ORDER BY r.Id, m.Id
    """.format(repo_table=schema.repo_table, module_table=schema.module_table)

    repos = {}  # type: Dict[int, RepoWork]

    conn = sqlite3.connect(str(db_path))
    try:
        conn.row_factory = sqlite3.Row
        for row in conn.execute(sql):
            repo_id = int(row[0])
            calls = parse_module_calls(row[5])

            remote_call_count = 0
            for call in calls:
                source = str(call.get("source", ""))
                if not is_local_module_source(source):
                    remote_call_count += 1

            repo = repos.get(repo_id)
            if repo is None:
                repo = RepoWork(
                    repo_id=repo_id,
                    name=str(row[1] or ""),
                    full_name=str(row[2] or ""),
                )
                repos[repo_id] = repo

            repo.modules.append(
                ModuleWork(
                    module_id=int(row[3]),
                    path=str(row[4] or ""),
                    remote_call_count=remote_call_count,
                    total_call_count=len(calls),
                )
            )
    finally:
        conn.close()

    return list(repos.values())


def inspect_module_calls(db_path: Path, schema: SchemaInfo, repo_id: int) -> int:
    sql = """
        SELECT
            r.Id,
            r.Name,
            r.FullName,
            m.Id,
            m.Path,
            m.ModuleCalls
        FROM {repo_table} r
        JOIN {module_table} m ON m.RepositoryId = r.Id
        WHERE r.Id = ?
        ORDER BY m.Id
    """.format(repo_table=schema.repo_table, module_table=schema.module_table)

    conn = sqlite3.connect(str(db_path))
    try:
        conn.row_factory = sqlite3.Row
        rows = list(conn.execute(sql, (repo_id,)))
    finally:
        conn.close()

    if not rows:
        print("No repository found with Id = {}".format(repo_id))
        return 1

    print(
        "Repository {}: {} ({})".format(
            int(rows[0][0]),
            str(rows[0][1] or ""),
            str(rows[0][2] or ""),
        )
    )

    for row in rows:
        module_id = int(row[3])
        module_path = str(row[4] or "")
        calls = parse_module_calls(row[5])

        print("\nModule {}: {}".format(module_id, module_path))
        if not calls:
            print("  (no module calls)")
            continue

        for index, call in enumerate(calls, start=1):
            print("  Call {}:".format(index))
            print(json.dumps(call, indent=2, ensure_ascii=False))

    return 0


def filter_repos(repos: List[RepoWork], args: argparse.Namespace) -> List[RepoWork]:
    selected = repos
    if args.repo_ids:
        wanted = set(args.repo_ids)
        selected = [repo for repo in selected if repo.repo_id in wanted]
    if args.start_repo_id is not None:
        selected = [repo for repo in selected if repo.repo_id >= args.start_repo_id]
    if args.end_repo_id is not None:
        selected = [repo for repo in selected if repo.repo_id <= args.end_repo_id]
    if args.limit is not None:
        selected = selected[: args.limit]
    return selected


def resolve_archive_path(archives_dir: Path, repo: RepoWork, template: str) -> Optional[Path]:
    placeholders = {
        "id": repo.repo_id,
        "name": repo.name,
        "full_name": repo.full_name,
        "full_name_safe": sanitize_for_filename(repo.full_name),
    }

    if template != "auto":
        candidate = archives_dir / template.format(**placeholders)
        return candidate if candidate.exists() else None

    exact_names = [
        "{}.tar.gz".format(repo.repo_id),
        "{}.tar.gz".format(repo.name),
        "{}.tar.gz".format(sanitize_for_filename(repo.name)),
        "{}.tar.gz".format(repo.full_name.replace("/", "_")),
        "{}.tar.gz".format(repo.full_name.replace("/", "__")),
        "{}.tar.gz".format(sanitize_for_filename(repo.full_name)),
    ]
    for name in exact_names:
        candidate = archives_dir / name
        if candidate.exists():
            return candidate

    patterns = [
        "*{}*.tar.gz".format(repo.repo_id),
        "*{}*.tar.gz".format(sanitize_for_filename(repo.name)) if repo.name else None,
        "*{}*.tar.gz".format(sanitize_for_filename(repo.full_name)) if repo.full_name else None,
    ]

    matches = []  # type: List[Path]
    for pattern in patterns:
        if pattern:
            matches.extend(sorted(archives_dir.glob(pattern)))

    unique_matches = []  # type: List[Path]
    seen = set()
    for match in matches:
        resolved = str(match.resolve())
        if resolved not in seen:
            seen.add(resolved)
            unique_matches.append(match)

    if len(unique_matches) == 1:
        return unique_matches[0]
    return None


def normalize_module_relpath(path_value: str) -> Path:
    if not path_value or path_value in (".", "./"):
        return Path(".")
    return Path(path_value)


def relpath_parts(path_value: str) -> Tuple[str, ...]:
    path_obj = normalize_module_relpath(path_value)
    if str(path_obj) == ".":
        return tuple()
    return tuple(path_obj.parts)


def is_prefix(prefix: Tuple[str, ...], value: Tuple[str, ...]) -> bool:
    return len(prefix) <= len(value) and prefix == value[: len(prefix)]


def paths_overlap(path_a: str, path_b: str) -> bool:
    parts_a = relpath_parts(path_a)
    parts_b = relpath_parts(path_b)
    return is_prefix(parts_a, parts_b) or is_prefix(parts_b, parts_a)


def is_safe_to_delete_module_path(failed_path: str, kept_paths: Set[str]) -> bool:
    norm_failed = str(normalize_module_relpath(failed_path))
    if norm_failed == ".":
        return False
    for kept in kept_paths:
        if paths_overlap(norm_failed, kept):
            return False
    return True


def detect_repo_root(extract_dir: Path, modules: Iterable[ModuleWork]) -> Path:
    module_paths = [normalize_module_relpath(module.path) for module in modules]
    candidates = [extract_dir]
    for child in sorted(extract_dir.iterdir()):
        if child.is_dir():
            candidates.append(child)

    best = extract_dir
    best_score = -1

    for candidate in candidates:
        score = 0
        for rel in module_paths:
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


def extract_archive(archive_path: Path, extract_dir: Path) -> None:
    subprocess.run(
        ["tar", "-xzf", str(archive_path), "-C", str(extract_dir)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def create_archive(source_dir: Path, archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["tar", "-czf", str(archive_path), "-C", str(source_dir), "."],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def terraform_command(args: argparse.Namespace) -> List[str]:
    if args.terraform_command == "get":
        return [args.terraform_bin, "get", "-no-color"]  # intentionally wrong placeholder to catch if used
    return [args.terraform_bin, "init", "-backend=false", "-input=false", "-no-color"]


def safe_unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def delete_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        safe_unlink(path)
    elif path.is_dir():
        shutil.rmtree(str(path), ignore_errors=True)


def prune_empty_parents(start_dir: Path, stop_dir: Path) -> None:
    current = start_dir
    while True:
        if current == stop_dir:
            return
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def run_terraform(module_dir: Path, args: argparse.Namespace) -> Tuple[subprocess.CompletedProcess, float, List[str]]:
    command = terraform_command(args)
    env = os.environ.copy()
    env.setdefault("TF_IN_AUTOMATION", "1")
    env.setdefault("TF_INPUT", "0")
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GIT_ASKPASS", "/bin/false")
    env.setdefault("SSH_ASKPASS", "/bin/false")

    start = time.time()
    try:
        completed = subprocess.run(
            command,
            cwd=str(module_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=args.terraform_timeout,
        )
        duration = time.time() - start
        return completed, duration, command
    finally:
        delete_path(module_dir / ".terraform")

def group_modules_by_path(modules: List[ModuleWork]) -> Dict[str, List[ModuleWork]]:
    grouped = {}  # type: Dict[str, List[ModuleWork]]
    for module in modules:
        path_key = str(normalize_module_relpath(module.path))
        grouped.setdefault(path_key, []).append(module)
    return grouped


def clone_module_result_for_module(base: ModuleResult, module_id: int) -> ModuleResult:
    return ModuleResult(
        module_id=module_id,
        repo_id=base.repo_id,
        path=base.path,
        status=base.status,
        remote_call_count=base.remote_call_count,
        total_call_count=base.total_call_count,
        command=list(base.command) if base.command else None,
        returncode=base.returncode,
        stdout=base.stdout,
        stderr=base.stderr,
        duration_sec=base.duration_sec,
        note=base.note,
    )


def prune_failed_module_dirs(repo_root: Path, kept_paths: Set[str], failed_paths: Set[str]) -> List[str]:
    pruned = []
    candidates = sorted(
        failed_paths,
        key=lambda p: (len(relpath_parts(p)), p),
        reverse=True,
    )
    for rel_path in candidates:
        if not is_safe_to_delete_module_path(rel_path, kept_paths):
            continue
        target = repo_root / normalize_module_relpath(rel_path)
        if target.exists():
            delete_path(target)
            prune_empty_parents(target.parent, repo_root)
            pruned.append(rel_path)
    return pruned


def process_repo(repo: RepoWork, archive_path: Path, args: argparse.Namespace, output_dir: Path) -> RepoResult:
    start = time.time()
    output_archive = output_dir / archive_path.name

    result = RepoResult(
        repo_id=repo.repo_id,
        full_name=repo.full_name,
        archive_in=str(archive_path),
        archive_out=str(output_archive),
        status="unknown",
    )

    if output_archive.exists() and not args.overwrite:
        result.status = "output_exists"
        result.note = "Output archive exists; rerun with --overwrite"
        result.duration_sec = time.time() - start
        return result

    tmp_parent = args.work_dir if args.work_dir else None
    tmp_ctx = tempfile.TemporaryDirectory(prefix="terrads_repo_{}_".format(repo.repo_id), dir=tmp_parent)
    extract_dir = Path(tmp_ctx.name)

    try:
        extract_archive(archive_path, extract_dir)
        repo_root = detect_repo_root(extract_dir, repo.modules)
        result.repo_root = str(repo_root)

        grouped = group_modules_by_path(repo.modules)
        kept_paths = set()    # type: Set[str]
        failed_paths = set()  # type: Set[str]

        for path_key in sorted(grouped.keys()):
            path_modules = grouped[path_key]
            first = path_modules[0]
            module_dir = (repo_root / normalize_module_relpath(path_key)).resolve()

            base_result = ModuleResult(
                module_id=first.module_id,
                repo_id=repo.repo_id,
                path=path_key,
                status="unknown",
                remote_call_count=first.remote_call_count,
                total_call_count=first.total_call_count,
            )

            if not module_dir.exists():
                base_result.status = "missing_path"
                base_result.note = "Module path does not exist: {}".format(module_dir)
                result.skipped_modules += len(path_modules)
                failed_paths.add(path_key)
            elif not has_terraform_files(module_dir):
                base_result.status = "no_tf_files"
                base_result.note = "No .tf or .tf.json files in: {}".format(module_dir)
                result.skipped_modules += len(path_modules)
                failed_paths.add(path_key)
            else:
                delete_path(module_dir / ".terraform")
                result.attempted_modules += len(path_modules)

                try:
                    completed, duration, command = run_terraform(module_dir, args)
                    base_result.command = command
                    base_result.returncode = completed.returncode
                    base_result.stdout = completed.stdout
                    base_result.stderr = completed.stderr
                    base_result.duration_sec = duration

                    if completed.returncode == 0:
                        base_result.status = "ok"
                        result.succeeded_modules += len(path_modules)
                        kept_paths.add(path_key)
                    else:
                        delete_path(module_dir / ".terraform")
                        base_result.status = "terraform_failed"
                        result.failed_modules += len(path_modules)
                        failed_paths.add(path_key)

                except subprocess.TimeoutExpired as exc:
                    delete_path(module_dir / ".terraform")
                    base_result.command = terraform_command(args)
                    base_result.status = "timeout"
                    base_result.duration_sec = float(args.terraform_timeout)
                    base_result.note = "Timed out after {} seconds".format(args.terraform_timeout)
                    base_result.stdout = exc.stdout or ""
                    base_result.stderr = exc.stderr or ""
                    result.failed_modules += len(path_modules)
                    failed_paths.add(path_key)

            for module in path_modules:
                mod_result = clone_module_result_for_module(base_result, module.module_id)
                mod_result.remote_call_count = module.remote_call_count
                mod_result.total_call_count = module.total_call_count
                result.modules.append(mod_result)

        if result.succeeded_modules == 0:
            result.status = "no_successful_modules"
            result.archive_out = None
            result.note = "No module succeeded; repository dropped from output dataset"
            result.duration_sec = time.time() - start
            return result

        pruned = prune_failed_module_dirs(repo_root, kept_paths, failed_paths)
        if pruned:
            result.note = "Pruned {} failed module path(s): {}".format(len(pruned), ", ".join(sorted(pruned)))

        output_dir.mkdir(parents=True, exist_ok=True)
        tmp_archive_fd, tmp_archive_name = tempfile.mkstemp(
            prefix=archive_path.stem + ".",
            suffix=".tar.gz",
            dir=str(output_dir),
        )
        os.close(tmp_archive_fd)
        tmp_archive = Path(tmp_archive_name)

        try:
            create_archive(extract_dir, tmp_archive)
            os.replace(str(tmp_archive), str(output_archive))
        finally:
            if tmp_archive.exists():
                safe_unlink(tmp_archive)

        if result.failed_modules == 0 and result.skipped_modules == 0:
            result.status = "ok"
        else:
            result.status = "partial"

        result.duration_sec = time.time() - start
        return result

    except subprocess.CalledProcessError as exc:
        result.status = "archive_error"
        result.note = "Command failed: {}".format(" ".join(exc.cmd))
        result.duration_sec = time.time() - start
        return result

    finally:
        if args.keep_workdir:
            print("[KEEP] {}".format(extract_dir), file=sys.stderr, flush=True)
        else:
            tmp_ctx.cleanup()


def process_repo_safe(repo: RepoWork, archive_path: Path, args: argparse.Namespace, output_dir: Path) -> RepoResult:
    try:
        return process_repo(repo, archive_path, args, output_dir)
    except Exception as exc:
        return RepoResult(
            repo_id=repo.repo_id,
            full_name=repo.full_name,
            archive_in=str(archive_path),
            archive_out=str(output_dir / archive_path.name),
            status="unexpected_error",
            note=repr(exc),
        )


def default_output_db_path(input_db: Path) -> Path:
    return input_db.with_name(input_db.stem + ".materialized.sqlite")


def build_keep_sets(results: List[RepoResult]) -> Tuple[Set[int], Set[int]]:
    keep_module_ids = set()  # type: Set[int]
    keep_repo_ids = set()    # type: Set[int]

    for repo in results:
        repo_kept_any = False
        for module in repo.modules:
            if module.status == "ok":
                keep_module_ids.add(module.module_id)
                repo_kept_any = True
        if repo_kept_any and repo.archive_out:
            keep_repo_ids.add(repo.repo_id)

    return keep_module_ids, keep_repo_ids


def insert_many(conn: sqlite3.Connection, sql: str, rows: Iterable[Tuple], batch_size: int = 1000) -> None:
    batch = []
    for row in rows:
        batch.append(row)
        if len(batch) >= batch_size:
            conn.executemany(sql, batch)
            batch = []
    if batch:
        conn.executemany(sql, batch)


def write_filtered_database(
    input_db: Path,
    output_db: Path,
    schema: SchemaInfo,
    results: List[RepoResult],
    overwrite: bool,
) -> Path:
    if output_db.exists():
        if overwrite:
            output_db.unlink()
        else:
            raise SystemExit("Output database already exists: {}. Use --overwrite.".format(output_db))

    shutil.copy2(str(input_db), str(output_db))

    keep_module_ids, keep_repo_ids = build_keep_sets(results)

    conn = sqlite3.connect(str(output_db))
    try:
        conn.execute("PRAGMA foreign_keys = OFF")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS RepoMaterialization (
                RepositoryId INTEGER,
                FullName TEXT,
                ArchiveIn TEXT,
                ArchiveOut TEXT,
                Status TEXT,
                RepoRoot TEXT,
                AttemptedModules INTEGER,
                SucceededModules INTEGER,
                FailedModules INTEGER,
                SkippedModules INTEGER,
                DurationSec REAL,
                Note TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ModuleMaterialization (
                ModuleId INTEGER,
                RepositoryId INTEGER,
                Path TEXT,
                Status TEXT,
                RemoteCallCount INTEGER,
                TotalCallCount INTEGER,
                Command TEXT,
                ReturnCode INTEGER,
                DurationSec REAL,
                Note TEXT
            )
        """)

        conn.execute("DELETE FROM RepoMaterialization")
        conn.execute("DELETE FROM ModuleMaterialization")

        insert_many(
            conn,
            """
            INSERT INTO RepoMaterialization (
                RepositoryId, FullName, ArchiveIn, ArchiveOut, Status, RepoRoot,
                AttemptedModules, SucceededModules, FailedModules, SkippedModules,
                DurationSec, Note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    repo.repo_id,
                    repo.full_name,
                    repo.archive_in,
                    repo.archive_out,
                    repo.status,
                    repo.repo_root,
                    repo.attempted_modules,
                    repo.succeeded_modules,
                    repo.failed_modules,
                    repo.skipped_modules,
                    repo.duration_sec,
                    repo.note,
                )
                for repo in results
            ),
        )

        insert_many(
            conn,
            """
            INSERT INTO ModuleMaterialization (
                ModuleId, RepositoryId, Path, Status, RemoteCallCount, TotalCallCount,
                Command, ReturnCode, DurationSec, Note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    mod.module_id,
                    mod.repo_id,
                    mod.path,
                    mod.status,
                    mod.remote_call_count,
                    mod.total_call_count,
                    " ".join(mod.command) if mod.command else None,
                    mod.returncode,
                    mod.duration_sec,
                    mod.note,
                )
                for repo in results
                for mod in repo.modules
            ),
        )

        conn.execute("DROP TABLE IF EXISTS _KeepModuleIds")
        conn.execute("DROP TABLE IF EXISTS _KeepRepoIds")
        conn.execute("CREATE TEMP TABLE _KeepModuleIds (Id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TEMP TABLE _KeepRepoIds (Id INTEGER PRIMARY KEY)")

        insert_many(
            conn,
            "INSERT INTO _KeepModuleIds (Id) VALUES (?)",
            ((module_id,) for module_id in sorted(keep_module_ids)),
        )
        insert_many(
            conn,
            "INSERT INTO _KeepRepoIds (Id) VALUES (?)",
            ((repo_id,) for repo_id in sorted(keep_repo_ids)),
        )

        if schema.resource_table:
            conn.execute(
                """
                DELETE FROM {resource_table}
                WHERE ModuleId NOT IN (SELECT Id FROM _KeepModuleIds)
                """.format(resource_table=schema.resource_table)
            )

        conn.execute(
            """
            DELETE FROM {module_table}
            WHERE Id NOT IN (SELECT Id FROM _KeepModuleIds)
            """.format(module_table=schema.module_table)
        )
        conn.execute(
            """
            DELETE FROM {repo_table}
            WHERE Id NOT IN (SELECT Id FROM _KeepRepoIds)
            """.format(repo_table=schema.repo_table)
        )

        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()

    return output_db


def write_logs(results: List[RepoResult], log_dir: Path) -> Tuple[Path, Path]:
    log_dir.mkdir(parents=True, exist_ok=True)
    csv_path = log_dir / "repos.csv"
    jsonl_path = log_dir / "repos.jsonl"

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "repo_id",
                "full_name",
                "archive_in",
                "archive_out",
                "status",
                "repo_root",
                "attempted_modules",
                "succeeded_modules",
                "failed_modules",
                "skipped_modules",
                "duration_sec",
                "note",
            ],
        )
        writer.writeheader()
        for item in results:
            writer.writerow(
                {
                    "repo_id": item.repo_id,
                    "full_name": item.full_name,
                    "archive_in": item.archive_in,
                    "archive_out": item.archive_out,
                    "status": item.status,
                    "repo_root": item.repo_root,
                    "attempted_modules": item.attempted_modules,
                    "succeeded_modules": item.succeeded_modules,
                    "failed_modules": item.failed_modules,
                    "skipped_modules": item.skipped_modules,
                    "duration_sec": "{:.3f}".format(item.duration_sec),
                    "note": item.note,
                }
            )

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for item in results:
            fh.write(
                json.dumps(
                    {
                        "repo_id": item.repo_id,
                        "full_name": item.full_name,
                        "archive_in": item.archive_in,
                        "archive_out": item.archive_out,
                        "status": item.status,
                        "repo_root": item.repo_root,
                        "attempted_modules": item.attempted_modules,
                        "succeeded_modules": item.succeeded_modules,
                        "failed_modules": item.failed_modules,
                        "skipped_modules": item.skipped_modules,
                        "duration_sec": item.duration_sec,
                        "note": item.note,
                        "modules": [
                            {
                                "module_id": mod.module_id,
                                "repo_id": mod.repo_id,
                                "path": mod.path,
                                "status": mod.status,
                                "remote_call_count": mod.remote_call_count,
                                "total_call_count": mod.total_call_count,
                                "command": mod.command,
                                "returncode": mod.returncode,
                                "duration_sec": mod.duration_sec,
                                "note": mod.note,
                                "stdout": mod.stdout,
                                "stderr": mod.stderr,
                            }
                            for mod in item.modules
                        ],
                    },
                    ensure_ascii=False,
                ) + "\n"
            )

    return csv_path, jsonl_path


def print_summary(results: List[RepoResult]) -> None:
    total = len(results)
    statuses = {}  # type: Dict[str, int]
    attempted = 0
    succeeded = 0
    failed = 0
    skipped = 0

    for item in results:
        statuses[item.status] = statuses.get(item.status, 0) + 1
        attempted += item.attempted_modules
        succeeded += item.succeeded_modules
        failed += item.failed_modules
        skipped += item.skipped_modules

    print("Repositories processed: {}".format(total), flush=True)
    for status in sorted(statuses):
        print("  {}: {}".format(status, statuses[status]), flush=True)
    print("Modules attempted:  {}".format(attempted), flush=True)
    print("Modules succeeded:  {}".format(succeeded), flush=True)
    print("Modules failed:     {}".format(failed), flush=True)
    print("Modules skipped:    {}".format(skipped), flush=True)


def print_module_failures_if_verbose(result: RepoResult, verbose: bool) -> None:
    if not verbose:
        return
    for module in result.modules:
        if module.status in ("terraform_failed", "timeout", "unexpected_error"):
            print("    module {} (id={}) -> {}".format(module.path, module.module_id, module.status), flush=True)
            if module.stdout:
                print("    --- stdout ---", flush=True)
                print(module.stdout.rstrip(), flush=True)
            if module.stderr:
                print("    --- stderr ---", flush=True)
                print(module.stderr.rstrip(), flush=True)


def build_jobs(
    repos: List[RepoWork],
    archives_dir: Path,
    output_dir: Path,
    archive_template: str,
    dry_run: bool,
) -> Tuple[List[Tuple[int, RepoWork, Path]], List[Tuple[int, RepoResult]]]:
    jobs = []  # type: List[Tuple[int, RepoWork, Path]]
    immediate_results = []  # type: List[Tuple[int, RepoResult]]

    for idx, repo in enumerate(repos, start=1):
        archive_path = resolve_archive_path(archives_dir, repo, archive_template)
        if archive_path is None:
            result = RepoResult(
                repo_id=repo.repo_id,
                full_name=repo.full_name,
                archive_in=None,
                archive_out=None,
                status="archive_not_found",
                note=(
                    "Could not resolve archive path. Pass --archive-template if your archive "
                    "filenames are not auto-detectable."
                ),
            )
            immediate_results.append((idx, result))
            print("[{}/{}] repo {}: archive not found".format(idx, len(repos), repo.repo_id), flush=True)
            continue

        if dry_run:
            result = RepoResult(
                repo_id=repo.repo_id,
                full_name=repo.full_name,
                archive_in=str(archive_path),
                archive_out=str(output_dir / archive_path.name),
                status="dry_run",
                note="Would process {} module(s)".format(len(repo.modules)),
            )
            immediate_results.append((idx, result))
            print(
                "[{}/{}] repo {} ({}) -> {} [{} modules]".format(
                    idx, len(repos), repo.repo_id, repo.full_name, archive_path.name, len(repo.modules)
                ),
                flush=True,
            )
            continue

        jobs.append((idx, repo, archive_path))

    return jobs, immediate_results


def run_jobs_sequential(
    jobs: List[Tuple[int, RepoWork, Path]],
    total_repos: int,
    args: argparse.Namespace,
    output_dir: Path,
) -> List[Tuple[int, RepoResult]]:
    indexed_results = []  # type: List[Tuple[int, RepoResult]]

    for idx, repo, archive_path in jobs:
        print(
            "[{}/{}] repo {} ({}) -> {} [{} modules]".format(
                idx, total_repos, repo.repo_id, repo.full_name, archive_path.name, len(repo.modules)
            ),
            flush=True,
        )

        result = process_repo_safe(repo, archive_path, args, output_dir)
        indexed_results.append((idx, result))

        print(
            "    status={} attempted={} ok={} failed={} skipped={}".format(
                result.status,
                result.attempted_modules,
                result.succeeded_modules,
                result.failed_modules,
                result.skipped_modules,
            ),
            flush=True,
        )
        print_module_failures_if_verbose(result, args.verbose)

    return indexed_results


def run_jobs_parallel(
    jobs: List[Tuple[int, RepoWork, Path]],
    total_repos: int,
    args: argparse.Namespace,
    output_dir: Path,
) -> List[Tuple[int, RepoResult]]:
    indexed_results = []  # type: List[Tuple[int, RepoResult]]

    if not jobs:
        return indexed_results

    max_in_flight = max(1, args.workers * 2)
    job_iter = iter(jobs)

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        in_flight = {}  # type: Dict[object, Tuple[int, RepoWork, Path]]

        def submit_one() -> bool:
            try:
                idx, repo, archive_path = next(job_iter)
            except StopIteration:
                return False

            print(
                "[{}/{}] queued repo {} ({}) -> {} [{} modules]".format(
                    idx, total_repos, repo.repo_id, repo.full_name, archive_path.name, len(repo.modules)
                ),
                flush=True,
            )
            future = executor.submit(process_repo_safe, repo, archive_path, args, output_dir)
            in_flight[future] = (idx, repo, archive_path)
            return True

        for _ in range(min(max_in_flight, len(jobs))):
            if not submit_one():
                break

        while in_flight:
            done, _ = wait(list(in_flight.keys()), return_when=FIRST_COMPLETED)

            for future in done:
                idx, repo, archive_path = in_flight.pop(future)
                result = future.result()
                indexed_results.append((idx, result))

                print(
                    "[{}/{}] done repo {} ({}) -> status={} attempted={} ok={} failed={} skipped={}".format(
                        idx,
                        total_repos,
                        repo.repo_id,
                        repo.full_name,
                        result.status,
                        result.attempted_modules,
                        result.succeeded_modules,
                        result.failed_modules,
                        result.skipped_modules,
                    ),
                    flush=True,
                )
                print_module_failures_if_verbose(result, args.verbose)

                submit_one()

    return indexed_results


def main() -> int:
    args = parse_args()

    db_path = Path(args.db).resolve()

    if args.module_calls_only:
        if args.repo_id is None:
            raise SystemExit("--repo-id is required with --module-calls-only")
        schema = detect_schema(db_path)
        return inspect_module_calls(db_path, schema, args.repo_id)

    if args.workers < 1:
        raise SystemExit("--workers must be >= 1")

    if args.archives_dir is None:
        raise SystemExit("--archives-dir is required unless --module-calls-only is set")

    output_db = Path(args.output_db).resolve() if args.output_db else default_output_db_path(db_path)
    archives_dir = Path(args.archives_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    log_dir = Path(args.log_dir).resolve()

    ensure_tool_exists("tar")
    if not args.dry_run:
        ensure_tool_exists(args.terraform_bin)

    if not args.dry_run and output_db.exists() and not args.overwrite:
        raise SystemExit("Output database already exists: {}. Use --overwrite.".format(output_db))

    schema = detect_schema(db_path)
    repos = load_repos(db_path, schema)
    repos = filter_repos(repos, args)

    if not repos:
        print("No repositories matched the selection.", flush=True)
        return 0

    print("Loaded {} repositories.".format(len(repos)), flush=True)
    print(
        "Using tables: repo={}, module={}, resource={}".format(
            schema.repo_table,
            schema.module_table,
            schema.resource_table if schema.resource_table else "<none>",
        ),
        flush=True,
    )
    print("Workers: {}".format(args.workers), flush=True)
    print("Terraform command: {}".format(args.terraform_command), flush=True)
    print("Terraform timeout: {}s".format(args.terraform_timeout), flush=True)

    jobs, immediate_results = build_jobs(
        repos=repos,
        archives_dir=archives_dir,
        output_dir=output_dir,
        archive_template=args.archive_template,
        dry_run=args.dry_run,
    )

    if args.dry_run:
        indexed_results = immediate_results
    elif args.workers == 1:
        indexed_results = immediate_results + run_jobs_sequential(
            jobs=jobs,
            total_repos=len(repos),
            args=args,
            output_dir=output_dir,
        )
    else:
        indexed_results = immediate_results + run_jobs_parallel(
            jobs=jobs,
            total_repos=len(repos),
            args=args,
            output_dir=output_dir,
        )

    results = [result for _, result in sorted(indexed_results, key=lambda x: x[0])]

    csv_path, jsonl_path = write_logs(results, log_dir)
    print_summary(results)
    print("Repo log written to:  {}".format(csv_path), flush=True)
    print("JSONL log written to: {}".format(jsonl_path), flush=True)

    if not args.dry_run:
        filtered_db = write_filtered_database(
            input_db=db_path,
            output_db=output_db,
            schema=schema,
            results=results,
            overwrite=args.overwrite,
        )
        print("Filtered SQLite written to: {}".format(filtered_db), flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
