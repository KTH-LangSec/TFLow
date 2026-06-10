#!/usr/bin/env python3
"""
RQ2 - Defense-Mechanism Prevalence Analysis (KICS-based).

Answers:
  "To what extent are the defenses associated with each of the five
   threat classes actually adopted in real-world Terraform programs?"

Pipeline:
  1. Run KICS with the 12 custom defense-detection Rego queries in
     ./defense-mechanism-detector/queries/terraform/custom.
  2. Classify every match by defense ID and threat class.
  3. Aggregate:
       - per-defense count,
       - per-class coverage,
       - per-file adoption (how many files use at least one defense per class),
       - co-occurrence with RQ1 sinks (where available).
  4. Emit JSON summaries and a console report.

The script is self-contained and does NOT depend on RQ1/RQ2 state; it
only consumes the KICS findings from the defense query directory.

Usage:
  python3 defense-mechanism.py --scan-dir ./dataset
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Set, Tuple


# ============================================================================
# 1. QUERY-ID -> DEFENSE INFO MAPPING
# ============================================================================

DEFENSE_MAP: Dict[str, Dict] = {
    "D001": {"name": "provider_pinning",            "threat_class": 1,
             "label": "Provider pinning"},
    "D002": {"name": "module_pinning",              "threat_class": 1,
             "label": "Module pinning"},
    "D003": {"name": "vendored_modules",            "threat_class": 1,
             "label": "Vendored modules (local path)"},
    "D004": {"name": "typed_inputs",                "threat_class": 2,
             "label": "Typed inputs (non-any type)"},
    "D005": {"name": "input_validation",            "threat_class": 2,
             "label": "Input validation blocks"},
    "D006": {"name": "runtime_checks",              "threat_class": 3,
             "label": "Runtime checks (check blocks)"},
    "D007": {"name": "destruction_guards",          "threat_class": 3,
             "label": "Destruction guards (prevent_destroy)"},
    "D008": {"name": "preconditions",               "threat_class": 3,
             "label": "Preconditions"},
    "D009": {"name": "protected_outputs",           "threat_class": 4,
             "label": "Protected outputs (sensitive/ephemeral)"},
    "D010": {"name": "protected_variables",         "threat_class": 4,
             "label": "Protected variables (sensitive/ephemeral)"},
    "D011": {"name": "ephemeral_state_boundaries",  "threat_class": 5,
             "label": "Ephemeral state boundaries (ephemeral / write-only)"},
    "D012": {"name": "hardened_remote_backends",    "threat_class": 5,
             "label": "Hardened remote backends"},
}

TC_NAMES = {
    1: "Supply-Chain Compromise",
    2: "Control-Plane / Input Compromise",
    3: "Runtime Execution Compromise",
    4: "Core-Artifact Compromise",
    5: "State / Backend Compromise",
}


# ============================================================================
# 2. KICS INVOCATION
# ============================================================================

def run_kics(scan_dir: str, queries_dir: str) -> Dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        output_name = "kics_results"
        cmd = [
            "kics", "scan",
            "-p", scan_dir,
            "-q", queries_dir,
            "-t", "Terraform",
            "-o", tmpdir,
            "--output-name", output_name,
            "--report-formats", "json",
            "--no-progress",
        ]
        print(f"Running: {' '.join(cmd)}", file=sys.stderr)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode not in (0, 20, 30, 40, 50, 60, 70):
            # 0 = no findings; 20/30/40/50/60/70 = findings of various severities
            # (KICS uses non-zero exit codes to signal severity, not failure).
            print(f"KICS stderr:\n{result.stderr}", file=sys.stderr)
            raise RuntimeError(f"KICS exited with code {result.returncode}")

        json_path = os.path.join(tmpdir, f"{output_name}.json")
        with open(json_path) as f:
            return json.load(f)


# ============================================================================
# 3. CORE ANALYSIS
# ============================================================================

def analyze_defenses(kics_data: Dict, scan_dir: str) -> Dict:
    # Per-defense occurrence count
    def_counter: Counter = Counter()
    # Per-threat-class count and file-set
    tc_counter: Counter = Counter()
    tc_files: Dict[int, Set[str]] = defaultdict(set)
    # File -> {defenses seen}
    file_defenses: Dict[str, Set[str]] = defaultdict(set)
    # Per-defense file-set
    def_files: Dict[str, Set[str]] = defaultdict(set)
    # Individual findings for auditability
    findings: List[Dict] = []

    for query in kics_data.get("queries", []):
        qid = query.get("query_id", "") or query.get("queryId", "")
        # KICS presents the defined metadata id (D001..D012); the same id is
        # stored under query_id / query_name depending on the KICS build.
        # Fall back to the query_name match.
        did = _resolve_defense_id(query)
        if did is None:
            continue

        info = DEFENSE_MAP[did]
        dname = info["name"]
        tclass = info["threat_class"]

        for f in query.get("files", []):
            file_name = f.get("file_name", "")
            # Normalize relative to scan_dir
            rel = _rel_path(file_name, scan_dir)
            line = f.get("line", 0)
            search_key = f.get("search_key", "")

            def_counter[dname] += 1
            def_files[dname].add(rel)
            tc_counter[tclass] += 1
            tc_files[tclass].add(rel)
            file_defenses[rel].add(dname)

            findings.append({
                "defense_id": did,
                "defense": dname,
                "threat_class": tclass,
                "file": rel,
                "line": line,
                "search_key": search_key,
            })

    # Aggregation
    total_files = kics_data.get("files_scanned", 0)
    files_with_any_defense = len(file_defenses)

    per_class = {}
    for tc in sorted(TC_NAMES.keys()):
        count = tc_counter.get(tc, 0)
        nfiles = len(tc_files.get(tc, set()))
        per_class[tc] = {
            "name": TC_NAMES[tc],
            "total_detections": count,
            "files_covered": nfiles,
            "files_covered_pct": round(nfiles / total_files * 100, 2) if total_files else 0.0,
        }

    per_defense = {}
    for did, info in DEFENSE_MAP.items():
        dname = info["name"]
        cnt = def_counter.get(dname, 0)
        nfiles = len(def_files.get(dname, set()))
        per_defense[did] = {
            "name": dname,
            "label": info["label"],
            "threat_class": info["threat_class"],
            "occurrences": cnt,
            "files": nfiles,
        }

    results = {
        "metadata": {
            "scan_dir": scan_dir,
            "timestamp": datetime.now().isoformat(),
            "total_tf_files_scanned": total_files,
            "tool": "KICS",
            "kics_version": kics_data.get("kics_version", "unknown"),
            "queries_total": len(DEFENSE_MAP),
        },
        "summary": {
            "total_defense_detections": sum(def_counter.values()),
            "files_with_any_defense": files_with_any_defense,
            "files_with_any_defense_pct":
                round(files_with_any_defense / total_files * 100, 2)
                if total_files else 0.0,
        },
        "per_defense": per_defense,
        "per_threat_class": per_class,
        "findings": findings,
    }
    return results


def _resolve_defense_id(query: Dict) -> str | None:
    """Return the D-ID for a KICS query entry or None if unknown."""
    # Primary path: the metadata.json "id" field is surfaced as query_id.
    for key in ("query_id", "queryId", "id"):
        qid = query.get(key, "")
        if qid and qid.upper() in DEFENSE_MAP:
            return qid.upper()

    # Fallback: match by query_name containing a defense label.
    qname = (query.get("query_name", "") or query.get("queryName", "") or "").lower()
    for did, info in DEFENSE_MAP.items():
        if info["label"].lower() in qname:
            return did
        if info["name"].lower() in qname:
            return did
        # Also the directory identifier
        if did.lower() in qname:
            return did
    return None


def _rel_path(file_name: str, scan_dir: str) -> str:
    sd = Path(scan_dir).resolve()
    try:
        p = Path(file_name).resolve()
        return str(p.relative_to(sd))
    except Exception:
        # Best-effort: strip the scan_dir basename prefix if present
        base = Path(scan_dir).name
        if base and base in file_name:
            idx = file_name.find(base)
            return file_name[idx + len(base) + 1:]
        return file_name


# ============================================================================
# 4. CONSOLE OUTPUT
# ============================================================================

def bar(label: str, count: int, max_count: int, width: int = 40) -> str:
    blen = int((count / max_count) * width) if max_count > 0 else 0
    return f"  {label:<48s} {'█' * blen}{'░' * (width - blen)} {count:>6,}"


def print_report(r: Dict) -> None:
    meta = r["metadata"]
    s = r["summary"]
    print()
    print("=" * 90)
    print("  RQ2: Defense-Mechanism Prevalence (KICS-based)")
    print(f"  Project: {meta['scan_dir']}")
    print(f"  Files:   {meta['total_tf_files_scanned']}  |  "
          f"KICS {meta.get('kics_version', '?')}")
    print("=" * 90)

    print(f"\n  Total defense detections:      {s['total_defense_detections']:>8,}")
    print(f"  Files with >= 1 defense:       {s['files_with_any_defense']:>8,} "
          f"({s['files_with_any_defense_pct']:.1f}%)")

    # Per defense
    print("\n  PER-DEFENSE OCCURRENCES")
    print("  " + "-" * 86)
    per_def = r["per_defense"]
    max_cnt = max((d["occurrences"] for d in per_def.values()), default=1)
    for did in sorted(per_def):
        d = per_def[did]
        label = f"[{did}] C{d['threat_class']} {d['label']}"
        print(bar(label, d["occurrences"], max_cnt))

    # Per class
    print("\n  PER-THREAT-CLASS SUMMARY")
    print("  " + "-" * 86)
    per_tc = r["per_threat_class"]
    max_tc = max((c["total_detections"] for c in per_tc.values()), default=1)
    for tc in sorted(per_tc):
        c = per_tc[tc]
        label = f"Class {tc}: {c['name']}"
        print(bar(label, c["total_detections"], max_tc))
        print(f"      files covered: {c['files_covered']:>5,} "
              f"({c['files_covered_pct']:.1f}%)")

    print()
    print("=" * 90)
    print()


# ============================================================================
# 5. MAIN
# ============================================================================

def main():
    ap = argparse.ArgumentParser(
        description="RQ2: defense-mechanism prevalence analysis.")
    ap.add_argument("--scan-dir", type=str,
                    default="./cloud-foundation-fabric-master")
    ap.add_argument("--queries-dir", type=str,
                    default="./defense-mechanism-detector/queries/terraform/custom")
    ap.add_argument("--output-dir", type=str, default="./results_rq2")
    args = ap.parse_args()

    if not os.path.isdir(args.scan_dir):
        print(f"ERROR: '{args.scan_dir}' not found.", file=sys.stderr)
        sys.exit(1)
    if not os.path.isdir(args.queries_dir):
        print(f"ERROR: '{args.queries_dir}' not found.", file=sys.stderr)
        sys.exit(1)

    print("Step 1: Running KICS scan for defense queries...", file=sys.stderr)
    kics_data = run_kics(args.scan_dir, args.queries_dir)
    print(f"  KICS scanned {kics_data.get('files_scanned', 0)} files; "
          f"found {kics_data.get('total_counter', 0)} matches.", file=sys.stderr)

    print("Step 2: Aggregating defense adoption statistics...", file=sys.stderr)
    results = analyze_defenses(kics_data, args.scan_dir)

    # Console report
    print_report(results)

    # Persist
    os.makedirs(args.output_dir, exist_ok=True)
    summary = {k: v for k, v in results.items() if k != "findings"}
    with open(os.path.join(args.output_dir, "rq2_results_summary.json"),
              "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    with open(os.path.join(args.output_dir, "rq2_results_full.json"),
              "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str)
    with open(os.path.join(args.output_dir, "kics_raw_output.json"),
              "w", encoding="utf-8") as f:
        json.dump(kics_data, f, indent=2, default=str)
    print(f"Results written to {args.output_dir}/", file=sys.stderr)


if __name__ == "__main__":
    main()
