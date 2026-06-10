# RQ1 — Source/Sink Prevalence in Real-World Terraform

This directory contains the artifact for the **prevalence** part of RQ1:

> *How prevalent are source-to-sink patterns in real-world Terraform IaC programs?*

The analysis uses [KICS](https://github.com/Checkmarx/kics) with a set of
**custom Rego queries** to statically detect candidate sources and sinks in
Terraform code, then aggregates the findings into per-defense / per-category /
per-threat-class statistics that back the numbers reported in the paper.

---

## Contents

```
prevalence/
├── prevalence.py                # main analysis driver (this README documents it)
└── sink-source-detector/
    └── queries/terraform/custom/   # custom KICS Rego queries (one dir per query)
        ├── 001-sink_data_external/      (metadata.json + query.rego)
        ├── 002-sink_local_file/
        ├── …
        └── 019-source_provider_block/
```

`prevalence.py` is **self-contained** and depends only on the Python standard
library plus the external `kics` binary. It does not import anything from the
`sink-source-detector/` folder — that folder simply holds the custom KICS Rego
queries it runs, one directory per query, each pairing a `metadata.json`
(declaring the query `id`, name, and description) with a `query.rego`
(the detection logic).

---

## What `prevalence.py` does

```
1. Invoke `kics scan` with the custom Rego queries against a target directory.
2. Parse the KICS JSON report.
3. Classify each finding as a source or a sink via its query ID (QUERY_MAP).
4. Aggregate:
     • per-source / per-sink counts and per-file counts
     • sinks grouped by category
     • per-file source→sink co-occurrence
     • threat-class coverage implied by the detected sinks
     • KICS built-in secret detections (collected separately)
5. Print a console report and write JSON results.
```

### Query taxonomy

Findings are mapped to a canonical label, a category, and the threat
class(es) they touch (see `QUERY_MAP` in [prevalence.py](prevalence.py)).

**Sinks (13)** grouped into categories:

| Category | Sinks |
| --- | --- |
| `direct_execution` | `data_external`, `local-exec`, `remote-exec` |
| `indirect_execution` | `local_file`, `terraform_data`, `templatefile` |
| `bootstrapping` | `metadata_startup_script`, `user_data`, `custom_data` |
| `graph_manipulation` | `null_resource_triggers`, `depends_on` |
| `exfiltration` | `output_value` |
| `credential_exposure` | `connection_block` |

**Sources (6 + tfvars)**: `variable_block`, `module_block`, `data_block`,
`locals_block`, `output_block`, `provider_block`, plus `*.tfvars` files counted
directly from the filesystem.

**Threat classes**:

| # | Name |
| --- | --- |
| 1 | Supply-Chain Compromise |
| 2 | Control-Plane and Input Compromise |
| 3 | Runtime Execution Compromise |
| 4 | Core Artifact Compromise |
| 5 | State and Backend Compromise |

---

## Requirements

- **Python ≥ 3.8** (standard library only — no `pip install` needed for `prevalence.py`).
- **KICS** on your `PATH`. Install from <https://github.com/Checkmarx/kics>
  (e.g. the released binary, or `docker run checkmarx/kics`). Verify with `kics version`.

---

## Usage

Run from inside this `prevalence/` directory so the relative query path resolves:

```bash
python3 prevalence.py \
  --scan-dir   /path/to/terraform/dataset \
  --queries-dir ./sink-source-detector/queries/terraform/custom \
  --output-dir ./results_rq1
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--scan-dir` | `./cloud-foundation-fabric-master` | Root directory of `.tf` files to scan |
| `--queries-dir` | `./sink-detector/queries/terraform/custom` | Directory of custom KICS Rego queries |
| `--output-dir` | `./results_rq1` | Where JSON results are written |

> **Note for reviewers:** the built-in `--queries-dir` default points at
> `./sink-detector/...`, but in this artifact the queries live in
> `./sink-source-detector/...`. Pass `--queries-dir
> ./sink-source-detector/queries/terraform/custom` explicitly (as shown above)
> so KICS finds them.

### Outputs

Written to `--output-dir`:

| File | Description |
| --- | --- |
| `rq1_results_full.json` | Full structured results, including every individual source/sink finding |
| `rq1_results_summary.json` | Summary without the per-finding detail (the numbers used in the paper) |
| `kics_raw_output.json` | Raw KICS report, kept for reproducibility |

A bar-chart summary (sources, sinks, sink categories, threat-class coverage,
top source→sink co-occurrences) is also printed to stdout.
