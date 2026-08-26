from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import hcl2

from .graph import PropagationGraph
from .models import ModuleCall, ModuleSummary
from .semantic import (
    SPECIAL_ATTRIBUTE_KIND_BY_NAME,
    SPECIAL_NESTED_KIND_BY_NAME,
    UNLABELED_NESTED_BLOCK_NAMES,
)

REFERENCE_PREFIXES = (
    "var.",
    "local.",
    "module.",
    "data.",
    "ephemeral.",
    "path.",
    "terraform.",
    "each.",
    "count.",
    "self.",
)

_INDEX = r"\[(?:[^\[\]\"']+|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')*\]"
_SEGMENT = rf"[A-Za-z0-9_\-]+(?:{_INDEX})*"
RESOURCE_REF_RE = re.compile(
    rf"\b[a-z][a-z0-9_]*_[a-z0-9_]+\.{_SEGMENT}(?:\.(?:\*|{_SEGMENT}))*"
)
BUILTIN_REF_RE = re.compile(
    rf"\b(?:var|local|module|data|ephemeral|path|terraform|each|count|self)\.{_SEGMENT}(?:\.(?:\*|{_SEGMENT}))*"
)
FUNCTION_REF_RE = re.compile(r"\b(file|templatefile)\s*\(", re.IGNORECASE)
REGISTRY_SHORTHAND_RE = re.compile(
    r"^(?:[A-Za-z0-9][A-Za-z0-9.-]*/)?[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+(?://.*)?$"
)


def qualify(module_path: str, symbol: str) -> str:
    if not module_path:
        return symbol
    if symbol.startswith(f"{module_path}."):
        return symbol
    return f"{module_path}.{symbol}"


def is_remote_source(source: str) -> bool:
    source = normalize_hcl_string(source)
    if source.startswith(("./", "../", "/", "~")):
        return False

    lowered = source.lower()
    if lowered.startswith(
        (
            "git::",
            "http://",
            "https://",
            "registry.",
            "registry.terraform.io/",
            "s3::",
            "ssh://",
            "hg::",
            "gcs::",
        )
    ):
        return True

    # Terraform Registry shorthand: namespace/name/provider or hostname/namespace/name/provider.
    return bool(REGISTRY_SHORTHAND_RE.match(source))


def normalize_hcl_string(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def normalize_hcl_identifier(value: str) -> str:
    return normalize_hcl_string(value)


def normalize_declared_type(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        normalized = normalize_hcl_string(value).strip()
        if normalized.startswith("${") and normalized.endswith("}"):
            normalized = normalized[2:-1].strip()
        return normalized
    return json.dumps(value, sort_keys=True, default=str)


def resolve_module_source(source: str, current_directory: Path, root_directory: Path) -> Optional[Path]:
    source = normalize_hcl_string(source)
    if not source or is_remote_source(source):
        return None

    normalized = source.replace("${path.module}", str(current_directory))
    normalized = normalized.replace("${path.root}", str(root_directory))

    candidate = Path(normalized)
    if not candidate.is_absolute():
        candidate = (current_directory / candidate).resolve()
    else:
        candidate = candidate.resolve()

    if candidate.is_dir():
        return candidate
    return None


def _is_relative_to(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def is_nested_block_list(value: Any) -> bool:
    if not isinstance(value, list) or not value:
        return False
    for item in value:
        if not isinstance(item, dict) or len(item) != 1:
            return False
        only_value = next(iter(item.values()))
        if not isinstance(only_value, dict):
            return False
    return True


def extract_string_references(text: str) -> Set[str]:
    builtin_matches = list(BUILTIN_REF_RE.finditer(text))
    builtin_spans = [(match.start(), match.end()) for match in builtin_matches]
    refs = {_canonicalize_reference(match.group(0)) for match in builtin_matches}
    for match in builtin_matches:
        for index_expression in _INDEX_RE.findall(match.group(0)):
            refs.update(extract_string_references(index_expression[1:-1]))
    for match in RESOURCE_REF_RE.finditer(text):
        start, end = match.start(), match.end()
        if any(start >= span_start and end <= span_end for span_start, span_end in builtin_spans):
            continue
        candidate = _canonicalize_reference(match.group(0))
        if _looks_like_file_token(candidate):
            continue
        refs.add(candidate)
    return refs


_INDEX_RE = re.compile(_INDEX)


def _canonicalize_reference(reference: str) -> str:
    """Map an HCL traversal to the graph's declaration-level node model."""

    normalized = _INDEX_RE.sub("", reference).replace(".*.", ".")
    parts = [part for part in normalized.split(".") if part and part != "*"]
    if len(parts) < 2:
        return normalized
    if parts[0] in {"var", "local"}:
        return ".".join(parts[:2])
    if parts[0] == "module" and len(parts) >= 3:
        return ".".join(parts[:3])
    if parts[0] in {"path", "terraform", "each", "count"}:
        return ".".join(parts[:2])
    return ".".join(parts)


def _looks_like_file_token(value: str) -> bool:
    if "/" in value or "\\" in value:
        return True
    tail = value.rsplit(".", 1)[-1]
    return tail in {"py", "sh", "bash", "ps1", "bat", "cmd"}


def expression_contains_template_or_file(text: str) -> bool:
    return bool(FUNCTION_REF_RE.search(text))


def pseudo_source_node_name(module_path: str, function_name: str, expression: str) -> str:
    digest = hashlib.sha1(expression.encode("utf-8")).hexdigest()[:12]
    return qualify(module_path, f"__semantic_source__.{function_name}.{digest}")


class TerraformGraphExtractor:
    """Parse Terraform modules and construct a propagation graph."""

    def __init__(
        self,
        root_directory: Path,
        include_remote_modules: bool = False,
        max_depth: int = 32,
        debug_module_resolution: bool = False,
    ) -> None:
        self.root_directory = root_directory.resolve()
        self.include_remote_modules = include_remote_modules
        self.max_depth = max_depth
        self.debug_module_resolution = debug_module_resolution
        self.graph = PropagationGraph()
        self.remote_module_dirs_by_key: Dict[str, Path] = {}
        self.remote_module_dirs_by_source: Dict[str, List[Path]] = {}
        if self.include_remote_modules:
            self._load_remote_module_manifest()

    def _debug_resolution(self, message: str) -> None:
        if self.debug_module_resolution:
            print(f"[module-resolution] {message}", file=sys.stderr)

    def extract(self) -> PropagationGraph:
        self.graph.add_node("execution_context", "execution_context", "", detail="root")
        self._parse_module(self.root_directory, "", depth=0, ancestry=())
        return self.graph

    def _load_remote_module_manifest(self) -> None:
        manifest_path = self.root_directory / ".terraform" / "modules" / "modules.json"
        if not manifest_path.is_file():
            self.graph.warnings.append(
                f"Remote modules requested but module manifest was not found: {manifest_path}"
            )
            self._debug_resolution(f"manifest not found at {manifest_path}")
            return

        try:
            with manifest_path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception as exc:  # pragma: no cover - defensive parsing guard
            self.graph.warnings.append(f"Failed to read remote module manifest {manifest_path}: {exc}")
            self._debug_resolution(f"failed to parse manifest {manifest_path}: {exc}")
            return

        records = payload.get("Modules", [])
        if not isinstance(records, list):
            self.graph.warnings.append(f"Remote module manifest has unexpected format: {manifest_path}")
            self._debug_resolution(f"manifest has invalid format at {manifest_path}")
            return

        for record in records:
            if not isinstance(record, dict):
                continue
            key = str(record.get("Key") or "")
            directory = record.get("Dir")
            source = record.get("Source")
            if not key or not isinstance(directory, str):
                continue

            resolved_directory = Path(directory)
            if not resolved_directory.is_absolute():
                resolved_directory = (self.root_directory / resolved_directory).resolve()
            else:
                resolved_directory = resolved_directory.resolve()

            self.remote_module_dirs_by_key[key] = resolved_directory
            if isinstance(source, str) and source:
                self.remote_module_dirs_by_source.setdefault(source, []).append(resolved_directory)

        self._debug_resolution(
            f"loaded manifest entries: keys={len(self.remote_module_dirs_by_key)}, "
            f"sources={len(self.remote_module_dirs_by_source)}"
        )

    def _module_call_key(self, module_path: str) -> str:
        if not module_path:
            return ""
        return module_path.replace("module.", "")

    def _resolve_remote_module_directory(self, module_path: str, source: str) -> Optional[Path]:
        key = self._module_call_key(module_path)
        directory = self.remote_module_dirs_by_key.get(key)
        if directory is not None:
            self._debug_resolution(
                f"resolved remote module by key: key={key} source={normalize_hcl_string(source)} dir={directory}"
            )
            return directory

        normalized_source = normalize_hcl_string(source)
        directories = self.remote_module_dirs_by_source.get(normalized_source, [])
        if len(directories) == 1:
            self._debug_resolution(
                f"resolved remote module by source: key={key} source={normalized_source} dir={directories[0]}"
            )
            return directories[0]
        if directories:
            self._debug_resolution(
                f"ambiguous source match for key={key} source={normalized_source}; candidates={len(directories)}"
            )
        else:
            self._debug_resolution(
                f"no manifest match for key={key} source={normalized_source}"
            )
        return None

    def _parse_module(
        self,
        directory: Path,
        module_path: str,
        depth: int,
        ancestry: Tuple[Path, ...],
    ) -> ModuleSummary:
        if depth > self.max_depth:
            summary = ModuleSummary(module_path=module_path, directory=directory)
            summary.parse_errors.append(f"Reached maximum recursion depth {self.max_depth}")
            self.graph.module_summaries[module_path] = summary
            return summary

        existing = self.graph.module_summaries.get(module_path)
        if existing is not None:
            return existing

        summary = ModuleSummary(module_path=module_path, directory=directory)
        self.graph.module_summaries[module_path] = summary

        if directory in ancestry:
            summary.parse_errors.append(f"Cycle detected while resolving module directory: {directory}")
            return summary

        directory_resolved = directory.resolve()
        installed_modules_root = (self.root_directory / ".terraform" / "modules").resolve()
        if _is_relative_to(directory_resolved, installed_modules_root):
            file_paths = list(sorted(directory.glob("*.tf"))) + list(sorted(directory.glob("*.tf.json")))
        else:
            file_paths = [
                path
                for path in list(sorted(directory.glob("*.tf"))) + list(sorted(directory.glob("*.tf.json")))
                if ".terraform" not in path.parts
            ]
        summary.source_files = [str(path) for path in file_paths]

        module_calls: List[ModuleCall] = []
        for file_path in file_paths:
            try:
                with file_path.open("r", encoding="utf-8") as handle:
                    parsed = json.load(handle) if file_path.name.endswith(".tf.json") else hcl2.load(handle)
            except Exception as exc:  # pragma: no cover - defensive parsing guard
                error = f"Failed to parse {file_path}: {exc}"
                summary.parse_errors.append(error)
                self.graph.warnings.append(error)
                continue

            self._walk_top_level(parsed, module_path, file_path, summary, module_calls)

        summary.module_calls.extend(module_calls)

        for call in module_calls:
            if not call.source:
                continue
            child_module_path = qualify(module_path, f"module.{call.label}")
            child_directory = resolve_module_source(call.source, directory, self.root_directory)
            if child_directory is None and self.include_remote_modules and is_remote_source(call.source):
                child_directory = self._resolve_remote_module_directory(child_module_path, call.source)
            if child_directory is not None:
                self._debug_resolution(
                    f"module={child_module_path} source={call.source} resolved_dir={child_directory}"
                )
            if child_directory is None:
                if is_remote_source(call.source):
                    if self.include_remote_modules:
                        self.graph.warnings.append(
                            f"Remote module source not resolved: {call.source} (module key {self._module_call_key(child_module_path)})"
                        )
                        self._debug_resolution(
                            f"remote module unresolved: module={child_module_path} source={call.source}"
                        )
                else:
                    self.graph.warnings.append(f"Module source could not be resolved as a local directory: {call.source}")
                    self._debug_resolution(
                        f"local module unresolved: module={child_module_path} source={call.source}"
                    )
                continue

            child_summary = self._parse_module(
                child_directory,
                child_module_path,
                depth=depth + 1,
                ancestry=ancestry + (directory,),
            )

            # Bridge parent module arguments to the child module's internal variables.
            for variable_name in child_summary.variables:
                public_input_node = qualify(module_path, f"module.{call.label}.{variable_name}")
                internal_var_node = qualify(child_module_path, f"var.{variable_name}")
                self.graph.add_node(
                    public_input_node, "module_input", module_path, call.source_file, call.label
                )
                self.graph.add_node(
                    internal_var_node, "variable", child_module_path, call.source_file, variable_name
                )
                self.graph.add_edge(public_input_node, internal_var_node, kind="module-input")

        return summary

    def _walk_top_level(
        self,
        parsed: Dict[str, Any],
        module_path: str,
        source_file: Path,
        summary: ModuleSummary,
        module_calls: List[ModuleCall],
    ) -> None:
        for block_type, block_value in parsed.items():
            if block_type == "variable":
                self._handle_variable_blocks(block_value, module_path, source_file, summary)
            elif block_type == "locals":
                self._handle_locals_blocks(block_value, module_path, source_file)
            elif block_type == "output":
                self._handle_output_blocks(block_value, module_path, source_file, summary)
            elif block_type == "module":
                self._handle_module_blocks(block_value, module_path, source_file, module_calls)
            elif block_type == "terraform":
                self._handle_terraform_blocks(block_value, module_path, source_file)
            elif block_type == "provider":
                self._handle_provider_blocks(block_value, module_path, source_file)
            elif block_type in {"import", "moved", "removed", "check"}:
                self._handle_meta_blocks(block_type, block_value, module_path, source_file)
            elif block_type == "resource":
                self._handle_resource_or_data_blocks(block_value, module_path, source_file, block_kind="resource")
            elif block_type == "data":
                self._handle_resource_or_data_blocks(block_value, module_path, source_file, block_kind="data")
            elif block_type == "ephemeral":
                self._handle_resource_or_data_blocks(block_value, module_path, source_file, block_kind="ephemeral")
            else:
                self._walk_generic_value(block_value, module_path, source_file, [], target_node=None)

    def _handle_variable_blocks(
        self,
        block_value: Any,
        module_path: str,
        source_file: Path,
        summary: ModuleSummary,
    ) -> None:
        for variable_name, body in self._iter_labelled_blocks(block_value):
            variable_name = normalize_hcl_identifier(variable_name)
            summary.variables.add(variable_name)
            internal_node = qualify(module_path, f"var.{variable_name}")
            variable_body = body if isinstance(body, dict) else {}
            variable_metadata = {
                "is_root_input": not bool(module_path),
                "has_default": "default" in variable_body,
                "has_validation": "validation" in variable_body,
                "declared_type": normalize_declared_type(variable_body.get("type")),
            }
            self.graph.add_node(
                internal_node,
                "variable",
                module_path,
                str(source_file),
                variable_name,
                metadata=variable_metadata,
                definition=True,
            )

            public_node = internal_node if not module_path else qualify(module_path, variable_name)
            if public_node != internal_node:
                self.graph.add_node(
                    public_node,
                    "module_input",
                    module_path,
                    str(source_file),
                    variable_name,
                    definition=True,
                )
                self.graph.add_edge(public_node, internal_node, kind="module-input")

            if isinstance(body, dict) and "default" in body:
                self._add_assignment_edge(body["default"], internal_node, module_path, source_file)

            if isinstance(body, dict):
                for key, value in body.items():
                    if key == "default":
                        continue
                    self._walk_generic_value(value, module_path, source_file, [key], target_node=internal_node)

    def _handle_locals_blocks(self, block_value: Any, module_path: str, source_file: Path) -> None:
        for _, body in self._iter_locals_blocks(block_value):
            if not isinstance(body, dict):
                continue
            for local_name, expression in body.items():
                local_name = normalize_hcl_identifier(local_name)
                target_node = qualify(module_path, f"local.{local_name}")
                self.graph.add_node(
                    target_node, "local", module_path, str(source_file), local_name, definition=True
                )
                self._add_assignment_edge(expression, target_node, module_path, source_file)

    def _handle_output_blocks(
        self,
        block_value: Any,
        module_path: str,
        source_file: Path,
        summary: ModuleSummary,
    ) -> None:
        for output_name, body in self._iter_labelled_blocks(block_value):
            output_name = normalize_hcl_identifier(output_name)
            summary.outputs.add(output_name)
            internal_node = qualify(module_path, f"output.{output_name}")
            self.graph.add_node(
                internal_node, "output", module_path, str(source_file), output_name, definition=True
            )
            if module_path:
                public_node = qualify(module_path, output_name)
                self.graph.add_node(
                    public_node,
                    "module_output",
                    module_path,
                    str(source_file),
                    output_name,
                    definition=True,
                )
                self.graph.add_edge(internal_node, public_node, kind="module-output")

            if isinstance(body, dict) and "value" in body:
                self._add_assignment_edge(body["value"], internal_node, module_path, source_file)

            if isinstance(body, dict):
                for key, value in body.items():
                    if key == "value":
                        continue
                    self._walk_generic_value(value, module_path, source_file, [key], target_node=internal_node)

    def _handle_module_blocks(
        self,
        block_value: Any,
        module_path: str,
        source_file: Path,
        module_calls: List[ModuleCall],
    ) -> None:
        for module_name, body in self._iter_labelled_blocks(block_value):
            module_name = normalize_hcl_identifier(module_name)
            if not isinstance(body, dict):
                continue
            raw_source = body.get("source")
            source = normalize_hcl_string(raw_source) if isinstance(raw_source, str) else raw_source
            call_module_path = qualify(module_path, f"module.{module_name}")
            self.graph.add_node(
                call_module_path,
                "module",
                module_path,
                str(source_file),
                module_name,
                definition=True,
            )
            call_args: Dict[str, Any] = {}
            if isinstance(source, str):
                source_node = qualify(module_path, f"module.{module_name}.source")
                self.graph.add_node(source_node, "module_source", module_path, str(source_file), module_name)
                self._add_assignment_edge(source, source_node, module_path, source_file)
            else:
                source_node = None
            for key, value in body.items():
                if key in {"source", "version", "providers", "__is_block__"}:
                    continue
                normalized_key = normalize_hcl_identifier(key)
                call_args[normalized_key] = value
                target_node = qualify(module_path, f"module.{module_name}.{normalized_key}")
                if normalized_key == "depends_on":
                    self.graph.add_node(
                        target_node,
                        "depends_on",
                        module_path,
                        str(source_file),
                        normalized_key,
                        definition=True,
                    )
                    self._add_assignment_edge(
                        value,
                        target_node,
                        module_path,
                        source_file,
                        reference_edge_kind="ordering",
                    )
                else:
                    self.graph.add_node(
                        target_node,
                        "module_input",
                        module_path,
                        str(source_file),
                        normalized_key,
                        definition=True,
                    )
                    self._add_assignment_edge(value, target_node, module_path, source_file)

            module_calls.append(
                ModuleCall(
                    label=module_name,
                    source=source if isinstance(source, str) else None,
                    args=call_args,
                    module_path=call_module_path,
                    source_file=str(source_file),
                )
            )

            if source_node is not None:
                self.graph.add_edge(source_node, qualify(module_path, f"module.{module_name}"), kind="module-source")

    def _handle_resource_or_data_blocks(
        self,
        block_value: Any,
        module_path: str,
        source_file: Path,
        block_kind: str,
    ) -> None:
        for outer_label, outer_body in self._iter_labelled_blocks(block_value):
            outer_label = normalize_hcl_identifier(outer_label)
            if not isinstance(outer_body, dict):
                continue
            for inner_label, body in self._iter_labelled_blocks(outer_body):
                inner_label = normalize_hcl_identifier(inner_label)
                if not isinstance(body, dict):
                    continue
                if block_kind == "resource":
                    base_node = qualify(module_path, f"{outer_label}.{inner_label}")
                    node_kind = "resource"
                elif block_kind == "data":
                    base_node = qualify(module_path, f"data.{outer_label}.{inner_label}")
                    node_kind = "data"
                else:
                    base_node = qualify(module_path, f"ephemeral.{outer_label}.{inner_label}")
                    node_kind = "ephemeral"

                self.graph.add_node(
                    base_node,
                    node_kind,
                    module_path,
                    str(source_file),
                    inner_label,
                    definition=True,
                )

                for attr_name, attr_value in body.items():
                    if self._handle_special_body_entry(
                        base_node,
                        attr_name,
                        attr_value,
                        module_path,
                        source_file,
                        self_base_node=base_node,
                    ):
                        continue
                    self._walk_attribute_value(
                        attr_value,
                        module_path,
                        source_file,
                        [base_node, attr_name],
                        self_base_node=base_node,
                    )

                if block_kind == "data" and outer_label == "template_file":
                    self._link_template_file_rendered(base_node, body, module_path, source_file)

    def _link_template_file_rendered(
        self,
        base_node: str,
        body: Dict[str, Any],
        module_path: str,
        source_file: Path,
    ) -> None:
        rendered_node = f"{base_node}.rendered"
        self.graph.add_node(rendered_node, "attribute", module_path, str(source_file), "rendered")

        if "template" in body:
            template_node = f"{base_node}.template"
            self.graph.add_node(template_node, "attribute", module_path, str(source_file), "template")
            self.graph.add_edge(template_node, rendered_node, kind="reference")

        vars_value = body.get("vars")
        if isinstance(vars_value, dict):
            for var_name in vars_value.keys():
                var_node = f"{base_node}.vars.{var_name}"
                self.graph.add_node(var_node, "attribute", module_path, str(source_file), var_name)
                self.graph.add_edge(var_node, rendered_node, kind="reference")
        elif vars_value is not None:
            vars_node = f"{base_node}.vars"
            self.graph.add_node(vars_node, "attribute", module_path, str(source_file), "vars")
            self.graph.add_edge(vars_node, rendered_node, kind="reference")

    def _walk_attribute_value(
        self,
        value: Any,
        module_path: str,
        source_file: Path,
        path_segments: List[str],
        self_base_node: Optional[str] = None,
    ) -> None:
        target_node = ".".join(path_segments)
        self.graph.add_node(target_node, "attribute", module_path, str(source_file), path_segments[-1])
        if self_base_node:
            self.graph.add_edge(target_node, self_base_node, kind="attribute-to-base")
        self._walk_generic_value(
            value,
            module_path,
            source_file,
            path_segments,
            target_node=target_node,
            self_base_node=self_base_node,
        )

    def _handle_terraform_blocks(self, block_value: Any, module_path: str, source_file: Path) -> None:
        terraform_node = qualify(module_path, "terraform")
        self.graph.add_node(terraform_node, "terraform", module_path, str(source_file), "terraform")

        for body in self._iter_unlabeled_block_bodies(block_value):
            for key, value in body.items():
                if key == "backend" and isinstance(value, list):
                    for backend_label, backend_body in self._iter_labelled_blocks(value):
                        backend_label = normalize_hcl_identifier(backend_label)
                        backend_node = qualify(module_path, f"terraform.backend.{backend_label}")
                        self.graph.add_node(
                            backend_node,
                            "backend_config",
                            module_path,
                            str(source_file),
                            backend_label,
                            definition=True,
                        )
                        if isinstance(backend_body, dict):
                            self._walk_semantic_body(backend_body, backend_node, module_path, source_file)
                elif key == "required_providers" and isinstance(value, list):
                    for provider_body in self._iter_unlabeled_block_bodies(value):
                        for provider_name, provider_value in provider_body.items():
                            provider_name = normalize_hcl_identifier(provider_name)
                            provider_node = qualify(module_path, f"terraform.required_providers.{provider_name}")
                            self.graph.add_node(provider_node, "provider_config", module_path, str(source_file), provider_name)
                            if isinstance(provider_value, dict):
                                self._walk_semantic_body(provider_value, provider_node, module_path, source_file)
                else:
                    self._walk_generic_value(value, module_path, source_file, [terraform_node, key], target_node=terraform_node)

    def _handle_provider_blocks(self, block_value: Any, module_path: str, source_file: Path) -> None:
        for provider_name, body in self._iter_labelled_blocks(block_value):
            provider_name = normalize_hcl_identifier(provider_name)
            alias = None
            if isinstance(body, dict) and isinstance(body.get("alias"), str):
                alias = normalize_hcl_string(body["alias"])
            provider_symbol = f"provider.{provider_name}.{alias}" if alias else f"provider.{provider_name}"
            provider_node = qualify(module_path, provider_symbol)
            self.graph.add_node(
                provider_node,
                "provider_config",
                module_path,
                str(source_file),
                f"{provider_name}.{alias}" if alias else provider_name,
                definition=True,
            )
            if isinstance(body, dict):
                self._walk_semantic_body(body, provider_node, module_path, source_file)

    def _handle_meta_blocks(self, block_type: str, block_value: Any, module_path: str, source_file: Path) -> None:
        if block_type == "check":
            for label, body in self._iter_labelled_blocks(block_value):
                label = normalize_hcl_identifier(label)
                node_id = qualify(module_path, f"check.{label}")
                self.graph.add_node(node_id, "check", module_path, str(source_file), label)
                if isinstance(body, dict):
                    self._walk_semantic_body(body, node_id, module_path, source_file)
            return

        for index, body in enumerate(self._iter_unlabeled_block_bodies(block_value)):
            node_id = qualify(module_path, f"{block_type}[{index}]")
            self.graph.add_node(node_id, block_type, module_path, str(source_file), str(index))
            self._walk_semantic_body(body, node_id, module_path, source_file)

    def _walk_semantic_body(
        self,
        body: Dict[str, Any],
        parent_node: str,
        module_path: str,
        source_file: Path,
        self_base_node: Optional[str] = None,
    ) -> None:
        for key, value in body.items():
            if key == "__is_block__":
                continue
            if self._handle_special_body_entry(parent_node, key, value, module_path, source_file, self_base_node):
                continue
            self._walk_generic_value(
                value,
                module_path,
                source_file,
                [parent_node, key],
                target_node=parent_node,
                self_base_node=self_base_node,
            )

    def _handle_special_body_entry(
        self,
        parent_node: str,
        key: str,
        value: Any,
        module_path: str,
        source_file: Path,
        self_base_node: Optional[str] = None,
    ) -> bool:
        if key in SPECIAL_ATTRIBUTE_KIND_BY_NAME:
            node_id = qualify(module_path, f"{parent_node}.{key}")
            node_kind = SPECIAL_ATTRIBUTE_KIND_BY_NAME[key]
            self.graph.add_node(node_id, node_kind, module_path, str(source_file), key)
            if self_base_node:
                edge_kind = "structural" if key == "depends_on" else "attribute-to-base"
                self.graph.add_edge(node_id, self_base_node, kind=edge_kind)
            if key == "depends_on":
                self._add_assignment_edge(
                    value,
                    node_id,
                    module_path,
                    source_file,
                    self_base_node,
                    reference_edge_kind="ordering",
                )
                return True
            if isinstance(value, (dict, list)):
                self._walk_generic_value(
                    value,
                    module_path,
                    source_file,
                    [node_id],
                    target_node=node_id,
                    self_base_node=self_base_node,
                )
            else:
                self._add_assignment_edge(value, node_id, module_path, source_file, self_base_node)
            return True

        if key in SPECIAL_NESTED_KIND_BY_NAME:
            nested_kind = SPECIAL_NESTED_KIND_BY_NAME[key]
            if key in UNLABELED_NESTED_BLOCK_NAMES and isinstance(value, list):
                for index, nested_body in enumerate(self._iter_unlabeled_block_bodies(value)):
                    node_id = qualify(module_path, f"{parent_node}.{key}[{index}]")
                    self.graph.add_node(node_id, nested_kind, module_path, str(source_file), str(index))
                    self._walk_semantic_body(nested_body, node_id, module_path, source_file, self_base_node)
                return True
            if isinstance(value, list):
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    for label, nested_body in item.items():
                        label = normalize_hcl_identifier(label)
                        node_id = qualify(module_path, f"{parent_node}.{key}.{label}")
                        node_kind = nested_kind
                        if key == "provisioner" and label in {"local-exec", "remote-exec"}:
                            node_kind = "local_exec" if label == "local-exec" else "remote_exec"
                        self.graph.add_node(node_id, node_kind, module_path, str(source_file), label)
                        if isinstance(nested_body, dict):
                            self._walk_semantic_body(nested_body, node_id, module_path, source_file, self_base_node)
                return True
            if isinstance(value, dict):
                node_id = qualify(module_path, f"{parent_node}.{key}")
                self.graph.add_node(node_id, nested_kind, module_path, str(source_file), key)
                self._walk_semantic_body(value, node_id, module_path, source_file, self_base_node)
                return True

        return False

    def _walk_generic_value(
        self,
        value: Any,
        module_path: str,
        source_file: Path,
        path_segments: List[str],
        target_node: Optional[str] = None,
        self_base_node: Optional[str] = None,
    ) -> None:
        if isinstance(value, str):
            self._add_assignment_edge(value, target_node, module_path, source_file, self_base_node)
            return

        if isinstance(value, dict):
            if target_node is not None:
                for key, nested_value in value.items():
                    if key == "__is_block__":
                        continue
                    if self._handle_special_body_entry(target_node, key, nested_value, module_path, source_file, self_base_node):
                        continue
                    nested_target = f"{target_node}.{key}"
                    self.graph.add_node(nested_target, "attribute", module_path, str(source_file), key)
                    if self_base_node:
                        self.graph.add_edge(nested_target, self_base_node, kind="attribute-to-base")
                    self._walk_generic_value(
                        nested_value,
                        module_path,
                        source_file,
                        path_segments + [key],
                        target_node=nested_target,
                        self_base_node=self_base_node,
                    )
            else:
                for key, nested_value in value.items():
                    self._walk_generic_value(
                        nested_value,
                        module_path,
                        source_file,
                        path_segments + [key],
                        target_node=None,
                        self_base_node=self_base_node,
                    )
            return

        if isinstance(value, list):
            if is_nested_block_list(value):
                for block in value:
                    for nested_block_name, nested_block_body in block.items():
                        if isinstance(nested_block_body, dict):
                            nested_segments = path_segments + [nested_block_name]
                            self._walk_generic_value(
                                nested_block_body,
                                module_path,
                                source_file,
                                nested_segments,
                                target_node=target_node,
                                self_base_node=self_base_node,
                            )
            else:
                for item in value:
                    self._walk_generic_value(
                        item,
                        module_path,
                        source_file,
                        path_segments,
                        target_node=target_node,
                        self_base_node=self_base_node,
                    )
            return

    def _add_assignment_edge(
        self,
        expression: Any,
        target_node: Optional[str],
        module_path: str,
        source_file: Path,
        self_base_node: Optional[str] = None,
        reference_edge_kind: str = "reference",
    ) -> None:
        if target_node is None:
            return

        resolved_references: Set[str] = set()
        for ref in self._extract_references(expression):
            if ref.startswith("self.") and self_base_node:
                resolved = f"{self_base_node}.{ref[len('self.'):] }"
                self.graph.add_node(resolved, "attribute", module_path, str(source_file), ref)
                self.graph.add_edge(resolved, target_node, kind=reference_edge_kind)
                resolved_references.add(resolved)
                continue
            resolved = self._resolve_reference(ref, module_path)
            if resolved:
                self.graph.add_node(
                    resolved,
                    self._node_kind_for_reference(ref),
                    module_path,
                    str(source_file),
                    ref,
                )
                self.graph.add_edge(resolved, target_node, kind=reference_edge_kind)
                resolved_references.add(resolved)

        if isinstance(expression, str) and expression_contains_template_or_file(expression):
            for function_name in ("file", "templatefile"):
                if re.search(rf"\b{function_name}\b\s*\(", expression, re.IGNORECASE):
                    node_kind = "file_input" if function_name == "file" else "templatefile"
                    pseudo_source = pseudo_source_node_name(module_path, function_name, expression)
                    self.graph.add_node(pseudo_source, node_kind, module_path, str(source_file), function_name)
                    self.graph.add_edge(pseudo_source, target_node, kind=function_name)
                    if function_name == "templatefile":
                        for resolved in resolved_references:
                            self.graph.add_edge(resolved, pseudo_source, kind="template-argument")

    def _extract_references(self, expression: Any) -> Set[str]:
        refs: Set[str] = set()
        if isinstance(expression, str):
            refs.update(extract_string_references(expression))
        elif isinstance(expression, dict):
            for key, value in expression.items():
                if isinstance(key, str):
                    refs.update(extract_string_references(key))
                refs.update(self._extract_references(value))
        elif isinstance(expression, list):
            for item in expression:
                refs.update(self._extract_references(item))
        return refs

    def _resolve_reference(self, reference: str, module_path: str) -> Optional[str]:
        if reference.startswith(("path.", "terraform.", "each.", "count.", "self.")):
            return reference
        if reference.startswith(REFERENCE_PREFIXES):
            return qualify(module_path, reference)
        if RESOURCE_REF_RE.fullmatch(reference):
            return qualify(module_path, reference)
        return None

    def _node_kind_for_reference(self, reference: str) -> str:
        if reference.startswith("var."):
            return "variable"
        if reference.startswith("local."):
            return "local"
        if reference.startswith("module."):
            if ".data." in reference:
                return "data"
            return "module_output"
        if reference.startswith("data."):
            return "data"
        if reference.startswith("ephemeral."):
            return "ephemeral"
        if reference.startswith(("path.", "terraform.", "each.", "count.", "self.")):
            return "builtin"
        return "resource"

    def _iter_labelled_blocks(self, block_value: Any) -> Iterable[Tuple[str, Any]]:
        if isinstance(block_value, list):
            for item in block_value:
                if isinstance(item, dict):
                    for label, body in item.items():
                        if label == "__is_block__":
                            continue
                        yield label, body
        elif isinstance(block_value, dict):
            for label, body in block_value.items():
                if label == "__is_block__":
                    continue
                yield label, body

    def _iter_locals_blocks(self, block_value: Any) -> Iterable[Tuple[str, Any]]:
        if isinstance(block_value, list):
            for item in block_value:
                if isinstance(item, dict):
                    yield "locals", {key: value for key, value in item.items() if key != "__is_block__"}
        elif isinstance(block_value, dict):
            yield "locals", {key: value for key, value in block_value.items() if key != "__is_block__"}

    def _iter_unlabeled_block_bodies(self, block_value: Any) -> Iterable[Dict[str, Any]]:
        if isinstance(block_value, list):
            for item in block_value:
                if isinstance(item, dict):
                    yield {key: value for key, value in item.items() if key != "__is_block__"}
        elif isinstance(block_value, dict):
            yield {key: value for key, value in block_value.items() if key != "__is_block__"}
