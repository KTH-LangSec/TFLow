#!/usr/bin/env python3
"""
RQ1 – Source-Sink Prevalence Analysis for Terraform Configurations (KICS-based).

Answers:
  "How prevalent are execution and exfiltration sinks in real-world
   Terraform configurations?"

Uses KICS with custom Rego queries to detect sources and sinks in Terraform
configurations. The queries are located in sink-detector/queries/terraform/custom/.

Pipeline:
  1. Invoke `kics scan` with custom Rego queries against the target directory.
  2. Parse the KICS JSON output.
  3. Classify each finding as source or sink based on query ID.
  4. Compute per-file co-occurrence and threat-class coverage.

Outputs:
  results_rq1/rq1_results_full.json    – full structured results
  results_rq1/rq1_results_summary.json – summary for the paper
  Console bar charts                    – printed to stdout

Usage:
  python3 RQ1.py --scan-dir ./cloud-foundation-fabric-master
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
from typing import Dict, List, Set

# ============================================================================
# 1.  QUERY-ID → SOURCE/SINK MAPPING
# ============================================================================

# Maps KICS query IDs to our source/sink classification.
# "type" is "source" or "sink"; "name" is the canonical label used in the paper.

QUERY_MAP = {
    # --- SINKS ---
    "001": {"type": "sink", "name": "data_external",           "category": "direct_execution",   "threat_classes": [1, 2, 3]},
    "002": {"type": "sink", "name": "local_file",              "category": "indirect_execution",  "threat_classes": [1, 3]},
    "003": {"type": "sink", "name": "local-exec",              "category": "direct_execution",    "threat_classes": [1, 2, 3, 5]},
    "004": {"type": "sink", "name": "remote-exec",             "category": "direct_execution",    "threat_classes": [1, 2, 3, 5]},
    "005": {"type": "sink", "name": "terraform_data",          "category": "indirect_execution",  "threat_classes": [1, 3, 5]},
    "006": {"type": "sink", "name": "null_resource_triggers",  "category": "graph_manipulation",  "threat_classes": [3, 5]},
    "008": {"type": "sink", "name": "output_value",            "category": "exfiltration",        "threat_classes": [1, 4, 5]},
    "009": {"type": "sink", "name": "templatefile",            "category": "indirect_execution",  "threat_classes": [1, 2, 3]},
    "010": {"type": "sink", "name": "depends_on",              "category": "graph_manipulation",  "threat_classes": [3]},
    "011": {"type": "sink", "name": "metadata_startup_script", "category": "bootstrapping",       "threat_classes": [1, 2, 3]},
    "012": {"type": "sink", "name": "user_data",               "category": "bootstrapping",       "threat_classes": [1, 2, 3]},
    "013": {"type": "sink", "name": "custom_data",             "category": "bootstrapping",       "threat_classes": [1, 2, 3]},
    "014": {"type": "sink", "name": "connection_block",        "category": "credential_exposure", "threat_classes": [1, 3]},
    # --- SOURCES ---
    "007": {"type": "source", "name": "variable_block",  "threat_classes": [2, 3, 4, 5]},
    "015": {"type": "source", "name": "module_block",    "threat_classes": [1]},
    "016": {"type": "source", "name": "data_block",      "threat_classes": [2, 3, 4]},
    "017": {"type": "source", "name": "locals_block",    "threat_classes": [3]},
    "018": {"type": "source", "name": "output_block",    "threat_classes": [4]},
    "019": {"type": "source", "name": "provider_block",  "threat_classes": [1, 2, 5]},
}

# Built-in KICS secret-detection queries (HIGH severity) are collected separately.
BUILTIN_SECRET_QUERIES = {
    "3e2d3b2f-c22a-4df1-9cc6-a7a0aebb0c99",  # Generic Secret
    "9fb1cd65-7a07-4531-9bcf-47589d0f82d6",  # Encryption Key
    "2f665079-c383-4b33-896e-88268c1fa258",  # Generic Private Key
    "487f4be7-3fd9-4506-a07a-eae252180c08",  # Generic Password
    "7f370dd5-eea3-4e5f-8354-3cb2506f9f13",  # Generic Access Key
    "baee238e-1921-4801-9c3f-79ae1d7b2cbc",  # Generic Token
}


# ============================================================================
# 2.  RUN KICS
# ============================================================================

def run_kics(scan_dir: str, queries_dir: str) -> Dict:
    """Run KICS scan and return the parsed JSON results."""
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
        # KICS returns exit code 50 when findings exist, 0 when none
        if result.returncode not in (0, 50):
            print(f"KICS stderr:\n{result.stderr}", file=sys.stderr)
            raise RuntimeError(f"KICS exited with code {result.returncode}")

        json_path = os.path.join(tmpdir, f"{output_name}.json")
        with open(json_path, "r") as f:
            return json.load(f)


# ============================================================================
# 3.  PARSE KICS OUTPUT
# ============================================================================

def parse_kics_results(kics_data: Dict, scan_dir: str) -> Dict:
    """Parse KICS JSON output into our source/sink structure."""

    # Count .tfvars files separately (KICS scans them but doesn't have a query for them)
    tfvars_files = sorted(
        list(Path(scan_dir).rglob("*.tfvars"))
        + list(Path(scan_dir).rglob("*.auto.tfvars"))
    )
    total_tfvars = len(set(str(f) for f in tfvars_files))
    total_tf = kics_data.get("files_scanned", 0)

    # Accumulators
    source_counts: Counter = Counter()
    sink_counts: Counter = Counter()
    
    # PRE-FILL COUNTS TO ENSURE 0 APPEARS IN JSON
    for qinfo in QUERY_MAP.values():
        if qinfo["type"] == "source":
            source_counts[qinfo["name"]] = 0
        elif qinfo["type"] == "sink":
            sink_counts[qinfo["name"]] = 0
            
    source_details: List[Dict] = []
    sink_details: List[Dict] = []
    files_with_sources: Dict[str, Set[str]] = defaultdict(set)
    files_with_sinks: Dict[str, Set[str]] = defaultdict(set)
    builtin_secrets: List[Dict] = []

    # Count tfvars as sources
    source_counts["tfvars_file"] = total_tfvars
    for fpath in tfvars_files:
        fp = str(fpath)
        source_details.append({"type": "source", "name": "tfvars_file", "file": fp, "line": 0})
        files_with_sources["tfvars_file"].add(fp)

    # Process each KICS query result
    for query in kics_data.get("queries", []):
        qid = query.get("query_id", "")
        qname = query.get("query_name", "")
        severity = query.get("severity", "")

        # Check if it's one of our custom queries
        if qid in QUERY_MAP:
            qinfo = QUERY_MAP[qid]
            for finding in query.get("files", []):
                file_name = finding.get("file_name", "")
                # Normalize path (KICS may use relative ../../../../ paths)
                if "cloud-foundation-fabric-master" in file_name:
                    # Extract from the project root onward
                    idx = file_name.find("cloud-foundation-fabric-master")
                    file_name = os.path.join(scan_dir, file_name[idx + len("cloud-foundation-fabric-master") + 1:])
                line = finding.get("line", 0)
                search_key = finding.get("search_key", "")

                record = {
                    "type": qinfo["type"],
                    "name": qinfo["name"],
                    "file": file_name,
                    "line": line,
                    "search_key": search_key,
                    "kics_query_id": qid,
                }

                if qinfo["type"] == "source":
                    source_counts[qinfo["name"]] += 1
                    source_details.append(record)
                    files_with_sources[qinfo["name"]].add(file_name)
                else:
                    record["category"] = qinfo["category"]
                    record["threat_classes"] = qinfo["threat_classes"]
                    sink_counts[qinfo["name"]] += 1
                    sink_details.append(record)
                    files_with_sinks[qinfo["name"]].add(file_name)

        # Collect built-in secret findings
        elif qid in BUILTIN_SECRET_QUERIES or severity == "HIGH":
            for finding in query.get("files", []):
                builtin_secrets.append({
                    "query_name": qname,
                    "query_id": qid,
                    "file": finding.get("file_name", ""),
                    "line": finding.get("line", 0),
                })

    # --- Source-sink co-occurrence per file ---
    sinks_by_file: Dict[str, List[str]] = defaultdict(list)
    for d in sink_details:
        sinks_by_file[d["file"]].append(d["name"])
    sources_by_file: Dict[str, List[str]] = defaultdict(list)
    for d in source_details:
        sources_by_file[d["file"]].append(d["name"])

    cooccurrence: Counter = Counter()
    all_files = set(list(sinks_by_file.keys()) + list(sources_by_file.keys()))
    for fpath in all_files:
        file_sources = set(sources_by_file.get(fpath, []))
        file_sinks = sinks_by_file.get(fpath, [])
        for sink in file_sinks:
            for src in file_sources:
                cooccurrence[(src, sink)] += 1

    # --- Threat-class coverage from sinks ---
    tc_from_sinks: Counter = Counter()
    # PRE-FILL THREAT CLASSES TO ENSURE 0 APPEARS IN JSON
    for tc in range(1, 6):
        tc_from_sinks[tc] = 0
        
    for d in sink_details:
        for tc in d.get("threat_classes", []):
            tc_from_sinks[tc] += 1

    # --- Aggregate sinks by category ---
    cat_counts: Dict[str, int] = defaultdict(int)
    # PRE-FILL CATEGORIES TO ENSURE 0 APPEARS IN JSON
    for qinfo in QUERY_MAP.values():
        if "category" in qinfo:
            cat_counts[qinfo["category"]] = 0
            
    for d in sink_details:
        cat_counts[d["category"]] += 1

    results = {
        "metadata": {
            "scan_dir": scan_dir,
            "timestamp": datetime.now().isoformat(),
            "total_tf_files": total_tf,
            "total_tfvars_files": total_tfvars,
            "tool": "KICS",
            "kics_version": kics_data.get("kics_version", "unknown"),
            "queries_total": kics_data.get("queries_total", 0),
            "queries_failed": kics_data.get("queries_failed_to_execute", 0),
        },
        "sources": {
            "counts": dict(source_counts.most_common()),
            "total": sum(source_counts.values()),
            "by_file_count": {
                k: len(v) for k, v in sorted(
                    files_with_sources.items(), key=lambda x: -len(x[1])
                )
            },
        },
        "sinks": {
            "counts": dict(sink_counts.most_common()),
            "total": sum(sink_counts.values()),
            "by_category": dict(sorted(cat_counts.items(), key=lambda x: -x[1])),
            "by_file_count": {
                k: len(v) for k, v in sorted(
                    files_with_sinks.items(), key=lambda x: -len(x[1])
                )
            },
        },
        "source_sink_cooccurrence": {
            f"{src}->{snk}": cnt
            for (src, snk), cnt in cooccurrence.most_common()
        },
        "threat_class_coverage": {
            str(tc): cnt for tc, cnt in sorted(tc_from_sinks.items())
        },
        "threat_class_names": {
            "1": "Supply-Chain Compromise",
            "2": "Control-Plane and Input Compromise",
            "3": "Runtime Execution Compromise",
            "4": "Core Artifact Compromise",
            "5": "State and Backend Compromise",
        },
        "builtin_secrets_detected": len(builtin_secrets),
        "source_details": source_details,
        "sink_details": sink_details,
    }

    return results


# ============================================================================
# 4.  CONSOLE OUTPUT
# ============================================================================

def bar(label: str, count: int, max_count: int, width: int = 40) -> str:
    if max_count == 0:
        bar_len = 0
    else:
        bar_len = int((count / max_count) * width)
    return f"  {label:<35s} {'█' * bar_len}{'░' * (width - bar_len)} {count:>6,}"


def print_results(results: Dict) -> None:
    meta = results["metadata"]
    print()
    print("=" * 80)
    print(f"  RQ1: Source-Sink Prevalence Analysis (KICS-based)")
    print(f"  Project: {meta['scan_dir']}")
    print(f"  Files:   {meta['total_tf_files']} scanned  |  {meta['total_tfvars_files']} .tfvars")
    print(f"  Tool:    KICS {meta.get('kics_version', '?')}  |  {meta['queries_total']} queries  |  {meta['queries_failed']} failed")
    print("=" * 80)

    # Sources
    src = results["sources"]
    print(f"\n  SOURCES (total: {src['total']:,})")
    print("  " + "-" * 76)
    max_s = max(src["counts"].values()) if src["counts"] else 1
    for name, count in sorted(src["counts"].items(), key=lambda x: -x[1]):
        print(bar(name, count, max_s))

    # Sinks
    snk = results["sinks"]
    print(f"\n  SINKS (total: {snk['total']:,})")
    print("  " + "-" * 76)
    max_k = max(snk["counts"].values()) if snk["counts"] else 1
    for name, count in sorted(snk["counts"].items(), key=lambda x: -x[1]):
        print(bar(name, count, max_k))

    # Sinks by category
    print(f"\n  SINKS BY CATEGORY")
    print("  " + "-" * 76)
    max_c = max(snk["by_category"].values()) if snk["by_category"] else 1
    for cat, count in sorted(snk["by_category"].items(), key=lambda x: -x[1]):
        print(bar(cat, count, max_c))

    # Threat-class coverage
    tc = results["threat_class_coverage"]
    tc_names = results["threat_class_names"]
    print(f"\n  THREAT-CLASS COVERAGE (from detected sinks)")
    print("  " + "-" * 76)
    max_t = max(int(v) for v in tc.values()) if tc else 1
    for cls_id, count in sorted(tc.items(), key=lambda x: -x[1]):
        label = f"Class {cls_id}: {tc_names.get(cls_id, '?')}"
        print(bar(label, count, max_t))

    # Top co-occurrences
    cooc = results["source_sink_cooccurrence"]
    if cooc:
        print(f"\n  TOP SOURCE→SINK CO-OCCURRENCES (per-file)")
        print("  " + "-" * 76)
        top_items = list(cooc.items())[:15]
        max_co = max(v for _, v in top_items) if top_items else 1
        for pair, count in top_items:
            print(bar(pair, count, max_co))

    # Built-in secrets
    secrets = results.get("builtin_secrets_detected", 0)
    if secrets > 0:
        print(f"\n  KICS BUILT-IN SECRET DETECTIONS: {secrets}")

    # Summary
    print()
    print("=" * 80)
    total_direct = sum(snk["counts"].get(s, 0) for s in ["local-exec", "remote-exec", "data_external"])
    total_indirect = sum(snk["counts"].get(s, 0) for s in ["templatefile", "terraform_data", "local_file", "user_data", "custom_data", "metadata_startup_script"])
    total_exfil = snk["counts"].get("output_value", 0)
    total_graph = sum(snk["counts"].get(s, 0) for s in ["depends_on", "null_resource_triggers"])

    print(f"  SUMMARY:")
    print(f"    Direct execution sinks:   {total_direct:>6,}  (local-exec, remote-exec, data_external)")
    print(f"    Indirect execution sinks: {total_indirect:>6,}  (templatefile, local_file, terraform_data, *_data)")
    print(f"    Exfiltration sinks:       {total_exfil:>6,}  (output blocks)")
    print(f"    Graph manipulation:       {total_graph:>6,}  (depends_on, null_resource)")
    print(f"    Total sinks:              {snk['total']:>6,}")
    print(f"    Total sources:            {src['total']:>6,}")
    print("=" * 80)
    print()


# ============================================================================
# 5.  MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="RQ1: KICS-based source-sink prevalence analysis for Terraform.",
    )
    parser.add_argument(
        "--scan-dir", type=str,
        default="./cloud-foundation-fabric-master",
        help="Directory of .tf files to scan.",
    )
    parser.add_argument(
        "--queries-dir", type=str,
        default="./sink-detector/queries/terraform/custom",
        help="Directory containing KICS Rego queries.",
    )
    parser.add_argument(
        "--output-dir", type=str, default="./results_rq1",
        help="Output directory for JSON results.",
    )
    args = parser.parse_args()

    if not os.path.isdir(args.scan_dir):
        print(f"ERROR: scan directory '{args.scan_dir}' not found.", file=sys.stderr)
        sys.exit(1)
    if not os.path.isdir(args.queries_dir):
        print(f"ERROR: queries directory '{args.queries_dir}' not found.", file=sys.stderr)
        sys.exit(1)

    # Step 1: Run KICS
    print("Step 1: Running KICS scan...", file=sys.stderr)
    kics_data = run_kics(args.scan_dir, args.queries_dir)
    print(f"  KICS found {kics_data.get('total_counter', 0)} total findings.", file=sys.stderr)

    # Step 2: Parse results
    print("Step 2: Parsing KICS output...", file=sys.stderr)
    results = parse_kics_results(kics_data, args.scan_dir)

    # Step 3: Print console output
    print_results(results)

    # Step 4: Save JSON
    os.makedirs(args.output_dir, exist_ok=True)

    full_path = os.path.join(args.output_dir, "rq1_results_full.json")
    with open(full_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"Full results saved to {full_path}", file=sys.stderr)

    summary = {k: v for k, v in results.items()
               if k not in ("source_details", "sink_details")}
    summary_path = os.path.join(args.output_dir, "rq1_results_summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"Summary saved to {summary_path}", file=sys.stderr)

    # Also save the raw KICS output for reproducibility
    kics_raw_path = os.path.join(args.output_dir, "kics_raw_output.json")
    with open(kics_raw_path, "w", encoding="utf-8") as f:
        json.dump(kics_data, f, indent=2, default=str)
    print(f"Raw KICS output saved to {kics_raw_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
