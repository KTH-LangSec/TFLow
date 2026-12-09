# Threat Classes and Source-Sink Mappings

Threat classes and subclasses of the paper (Section 4), with the assets they involve and their sources and sinks in the Terraform execution model.
The flow-dependent subclasses (C2.1–C2.3, C3.1–C3.3, C4.1) are implemented as TFLow queries in [`TFLow/source-sink-pairs.jsonc`](../TFLow/source-sink-pairs.jsonc).

| ID | Class | Subclass | Assets | Sources | Sinks / Gadgets |
|---|---|---|---|---|---|
| C1.1 | Supply-Chain Compromise | Module Supply Chain | Runner, provider identity, remote targets | `module source`, `module output reference` | `local-exec`, `remote-exec`, `data_external`, `templatefile`, `terraform_data`, `output`, `custom_data` |
| C1.2 | Supply-Chain Compromise | Provider Supply Chain | Runner, creds, infra APIs | `provider configuration block`, `backend or tfstate input`, built-in context values | Provider plugin execution, load path |
| C2.1 | Control-Plane and Input Compromise | Configuration Manipulation | Runner, target platforms | `variable block definition`, `data blocks`, `file-based inputs` | `resource block` |
| C2.2 | Control-Plane and Input Compromise | Execution-Domain Redirection | Backend, provider identity, state trust | `variable block definition`, `data blocks`, `tf state source` | `Backend Configuration`, `provider Configuration` |
| C2.3 | Control-Plane and Input Compromise | External Data Poisoning | Dependency graph, trusted inputs | `remote state output`, `data blocks` | `remote state backend`, `access control policies` |
| C3.1 | Runtime Execution Compromise | Direct Execution Sinks | Runner, connected targets | `variable block definition`, `file-based input usage`, `module output reference`, `remote state data source`, built-in context values | `local-exec`, `remote-exec`, `data_external` |
| C3.2 | Runtime Execution Compromise | Indirect Execution Sinks | Runner, files, derived state | `data source block definition`, `locals block definition`, `external data source`, `HTTP data source`, `module source attribute`, `module output reference`, built-in context values | `templatefile`, `terraform_data`, `custom_data`, `output`, local-file writes |
| C3.3 | Runtime Execution Compromise | Dependency-Graph Manipulation | Planned state, scheduling order | `variable block definition`, `locals block definition`, `module source attribute`, `module output reference`, built-in context values | `for_each`, `count`, `null_resource.triggers` |
| C4.1 | Core-Artifact Compromise | Secret Leakage | Secrets, review artifacts, CLI / CI logs | `variable block definition`, `data source block definition`, `remote state data source`, `module output reference`, `external data source`, `HTTP data source`, built-in context values | `output`, `custom_data`, logs |
| C4.2 | Core-Artifact Compromise | Plan Tampering | Plan files, review state | `variable block definition`, `data source block definition`, `locals block definition`, `file-based input usage`, `remote state data source`, `HTTP data source`, `external data source`, built-in context values | plan artifacts, `output` |
| C5.1 | State and Backend Compromise | State Secrecy Violations | State secrets, backend contents | `remote state data source`, `variable block definition`, `data source block definition`, `file-based input usage` | plan artifacts, `output`, `null_resource.triggers` |
| C5.2 | State and Backend Compromise | State Integrity Violations | Resource bindings, provider references | `backend or tfstate input`, `provider configuration block` | `remote-exec`, `local-exec`, `null_resource.triggers`, plan artifacts |
| C5.3 | State and Backend Compromise | Backend Trust Violations | Backend, remote-state access | `backend or tfstate input`, `provider configuration block`, `remote state data source` | backend client access, remote-state read/write |
