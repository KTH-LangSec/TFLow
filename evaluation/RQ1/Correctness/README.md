# TFlow ground-truth test suite

This directory contains hand-written positive and negative test programs for
TFlow's Terraform propagation graph and reachability analysis.  Each positive
test states an edge or path that must exist; each negative test states a path
that must not exist.  The suite tests the language and graph abstractions that
TFlow claims to support.  It includes every core function registered by
Terraform v1.15.8 and verifies TFlow's function-level contract: references in
arguments remain in the propagation graph.

## Test matrix

| Test file | Tests | Ground-truth dimension |
|---|---:|---|
| `test_references.py` | 17 | Traversals, indexing, splats, built-ins, module/data/resource references, module-source classification |
| `test_expression_families.py` | 10 | Operators, templates, heredocs, collections, conditionals, comprehensions, function families, and all 121 Terraform v1.15.8 core functions |
| `test_extractor_constructs.py` | 20 | Variables, locals, outputs, resources, data, ephemeral blocks, providers, backends, meta-blocks, provisioners, lifecycle, dynamic blocks, files, templates, and `.tf.json` |
| `test_modules.py` | 9 | Local, nested, repeated, cyclic, depth-limited, and manifest-resolved remote module wiring |
| `test_reachability.py` | 15 | Selectors, JSONC, path enumeration, limits, self paths, semantic edge filtering, aliases, and negative-flow cases |
| `test_configured_subclasses.py` | 9 | End-to-end paths for every subclass enabled in `source-sink-pairs.jsonc` |
| `test_graph_model.py` | 9 | Node/edge identity, metadata, definitions, merging, namespacing, serialization, DOT, and roles |
| `test_cli_runner.py` | 10 | Root discovery, generation, value-flow querying, path display, aggregation, `.tf.json`, and remote-module manifest retention |
| `test_terraform_fixture.py` | 3 | Cross-module positive flow and ordering-only negative flow in a fixture accepted by `terraform validate` |
| `test_extractor_basic.py` | 4 | Basic extraction and selector regressions |
| **Total** | **106** | |



## Running the suite

From the repository root. Please run this command from TFLOW directory. 
```bash
PYTHONPATH=TFLow python3 -m unittest discover -s TFLow/tests -v
```

