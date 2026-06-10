# RQ2 — Defense-Mechanism Prevalence in Real-World Terraform

This directory contains the artifact for the **defense-mechanism prevalence**
research question:

> *How widely are Terraform native defense mechanisms adopted in real-world configurations?*

The analysis uses [KICS](https://github.com/Checkmarx/kics) with **12 custom
Rego queries** that detect hardening / defensive constructs in Terraform code,
then aggregates how often each defense appears and how broadly each threat
class is covered across the scanned files.

---

## Contents

```
RQ2/
├── defense-mechanism.py            # main analysis driver (this README documents it)
└── defense-mechanism-detector/
    └── queries/terraform/custom/   # 12 custom KICS Rego queries (D001–D012)
        ├── 001-defense_provider_pinning/        (metadata.json + query.rego)
        ├── 002-defense_module_pinning/
        ├── …
        └── 012-defense_hardened_remote_backends/
```

`defense-mechanism.py` is **self-contained**: it depends only on the Python
standard library plus the external `kics` binary, and does **not** depend on the
RQ1 results. Each query directory pairs a `metadata.json` (declaring the
defense `id`, name, and description) with a `query.rego` (the detection logic).

---

## What `defense-mechanism.py` does

```
1. Invoke `kics scan` with the 12 defense-detection Rego queries.
2. Resolve each KICS match to its defense ID (D001–D012) via DEFENSE_MAP,
   matching on the metadata id and falling back to the query name.
3. Aggregate:
     • per-defense occurrence count and per-defense file count
     • per-threat-class detections and file coverage (count + % of files)
     • files using at least one defense (overall adoption)
     • individual findings (file + line) for auditability
4. Print a console report and write JSON results.
```

### Defense → threat-class mapping

The 12 defenses (see `DEFENSE_MAP` in
[defense-mechanism.py](defense-mechanism.py)):

| ID | Defense | Threat class |
| --- | --- | --- |
| D001 | Provider pinning | 1 — Supply-Chain Compromise |
| D002 | Module pinning | 1 — Supply-Chain Compromise |
| D003 | Vendored modules (local path) | 1 — Supply-Chain Compromise |
| D004 | Typed inputs (non-`any` type) | 2 — Control-Plane / Input Compromise |
| D005 | Input validation blocks | 2 — Control-Plane / Input Compromise |
| D006 | Runtime checks (`check` blocks) | 3 — Runtime Execution Compromise |
| D007 | Destruction guards (`prevent_destroy`) | 3 — Runtime Execution Compromise |
| D008 | Preconditions | 3 — Runtime Execution Compromise |
| D009 | Protected outputs (sensitive / ephemeral) | 4 — Core-Artifact Compromise |
| D010 | Protected variables (sensitive / ephemeral) | 4 — Core-Artifact Compromise |
| D011 | Ephemeral state boundaries (ephemeral / write-only) | 5 — State / Backend Compromise |
| D012 | Hardened remote backends | 5 — State / Backend Compromise |

---

## Requirements

- **Python ≥ 3.8** (standard library only — no `pip install` needed).
- **KICS** on your `PATH`. Install from <https://github.com/Checkmarx/kics>
  (released binary, or `docker run checkmarx/kics`). Verify with `kics version`.

---

## Usage

Run from inside this `RQ2/` directory so the default query path resolves:

```bash
python3 defense-mechanism.py \
  --scan-dir   /path/to/terraform/dataset \
  --queries-dir ./defense-mechanism-detector/queries/terraform/custom \
  --output-dir ./results_rq2
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--scan-dir` | `./cloud-foundation-fabric-master` | Root directory of `.tf` files to scan |
| `--queries-dir` | `./defense-mechanism-detector/queries/terraform/custom` | Directory of custom KICS Rego queries |
| `--output-dir` | `./results_rq2` | Where JSON results are written |

### Outputs

Written to `--output-dir`:

| File | Description |
| --- | --- |
| `rq2_results_summary.json` | Per-defense / per-threat-class aggregates (the numbers used in the paper) |
| `rq2_results_full.json` | Same, plus every individual finding (file + line) |
| `kics_raw_output.json` | Raw KICS report, kept for reproducibility |

The console report lists per-defense occurrences and a per-threat-class
summary with file-coverage percentages.
