# Playing with Fire

This repository contains the artifacts used in paper "Playing with Fire: A Systematic Study of Infrastructure-as-Code Security and its Ecosystem". 
It includes the evaluation results, the implementation of KICS queries using OPA, the confirmed proof-of-concept examples, and the TFLow analysis tooling that supports the paper's findings.

## Repository structure

```text
.
├── PoCs/                              # Proof-of-concept Terraform configurations
│   ├── Class-2&3/
│   │   ├── injection-data-source/
│   │   ├── injection-remote-state/
│   │   └── injection-tfvars/
│   ├── class-4/
│   ├── class-5/
│   └── README.md
├── ThreatModel/                       # Threat classes and source-sink mappings
│   └── README.md
├── TFLow/                             # Terraform data-flow analysis tool
│   ├── pg_extractor/                   
│   ├── TerraDS-data/                   
│   ├── tests/                          # Unit tests and Terraform fixtures for RQ1
│   ├── results/                        
│   ├── TFLow.py                        
│   ├── runner.py                       
│   ├── source-sink-pairs.jsonc         
│   ├── terrads_materialize_modules.py  
│   ├── requirements.txt
│   └── README.md
├── evaluation/                       # Artifacts organized by research question
│   ├── RQ1/
│   │   ├── Correctness/                  # TFLow correctness tests and fixtures
│   │   ├── FlowValidation/               # Manually validated TFLow results
│   │   └── UpstreamReported/             # Findings reported to upstream vendors
│   ├── RQ2/
│   │   └── reachability/                 # Reachability summaries and sample graphs
│   └── RQ3/
│       ├── KICS-REGO/
│       │   └── defense/                    # KICS/Rego defense-mechanism detector
│       ├── results_rq2_split_1/         # Partitioned KICS evaluation outputs
│       ├── results_rq2_split_2/
│       ├── results_rq2_split_3/
│       ├── results_rq2_split_4/
│       ├── results_rq2_split_5/
│       └── results_rq2_split_6/
└── README.md
```

- `evaluation/` contains the experimental outputs used to answer the paper's research questions, including correctness checks, validated flows, reachability artifacts, upstream reports, and KICS results.
- `PoCs/` contains demonstrations for threat Classes 2/3, 4, and 5.
- `ThreatModel/` lists the assets, sources, and sinks of each threat subclass.
- `TFLow/` contains the extractor, graph model, semantic analysis, runners, tests, and reachability configuration for the Terraform data-flow analysis tool.

## Notes

Additional README files in `PoCs/`, `ThreatModel/`, `TFLow/`, and the relevant evaluation subdirectories provide usage and artifact-specific details.

## Updated TerraDS Dataset
We use an updated version of the TerraDS dataset in the evaluation. This dataset is accessible at the [TerraDS Repository](https://figshare.com/s/c17bcc090520e61bf714). All IDs in the evaluation results correspond to the IDs in this updated dataset.
