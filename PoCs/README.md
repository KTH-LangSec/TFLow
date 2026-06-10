# Initial PoCs

Minimal proof-of-concept examples that confirmed the feasibility of the threats described in the paper. 

## Class 2 PoC: Control-Plane and Input Compromise

The examples under `Class-2&3/` are the PoCs collection for the paper's Class 2 and 3 threat model. 

### What this demonstrates

- Configuration Manipulation
  - Untrusted values can flow into variables, module arguments, or external inputs and change plan behavior.
  - The `injection-tfvars/` example illustrates this by passing attacker-influenced values through Terraform variables.

- Execution-Domain Redirection
  - Values can affect which backend, endpoint, or remote state is used during planning and apply.
  - The `injection-remote-state/` example shows how remote state can influence the configuration view.

- External Data Poisoning
  - Terraform may consume data from external sources and trust it during planning.
  - The `injection-data-source/` example illustrates how external data can shape the resulting configuration path.

## Class 3 PoC: Runtime Execution Compromise

The same `Class-2&3/` directory also provides the local intuition for the paper's Class 3 threat model. Injection to execution sinks is an extension of the Class 2 injection examples. PoCs use `local-exec` provisioners to show how injected values can reach execution contexts.

## Class 4 PoC: Core-Artifact Compromise

The Class 4 prototype in the `class-4/` folder is meant to show how Terraform-generated artifacts can become a security boundary.

### What this demonstrates

- Secret Leakage
  - Terraform outputs and saved plan artifacts can expose secret-like values that were passed through the configuration.
  - This is important because outputs and logs are often consumed by CI/CD systems, build artifacts, or later automation steps.

- Plan Tampering
  - A saved plan file (`.tfplan`) is not just a summary of future changes. it is an artifact that can be stored, copied, and later applied.
  - If an attacker can access or modify that artifact before deployment, they can change the intended operation or leak the values embedded in the plan.

## Class 5 PoC: State and Backend Compromise

The Class 5 prototype in the `class-5/` folder extends the local state/backend example with a real Terraform state file and an explicit backend path.

### What this demonstrates

- Subclass 1: State Secrecy Violations
  - The variable `state_secret` is stored in the Terraform state because it flows into the `tfcoremock_simple_resource.r1` value and the `terraform_data.backend_marker` resource.
  - Anyone who can read the backend-managed state file can recover the secret-like value, even if the configuration itself looks harmless.

- Subclass 2: State Integrity Violations
  - The same state file is the source of truth for Terraform's view of the deployment.
  - If an attacker changes the state record for `r0` or `r1`, the next `terraform apply` can create or replace resources based on attacker-controlled state rather than the real infrastructure.

- Subclass 3: Backend Trust Violations
  - The `backend "local" { path = "terraform.tfstate" }` block makes the backend boundary explicit.
  - Terraform trusts this state file as the authoritative snapshot for the run. If the file is replaced, redirected, or served from an attacker-controlled backend, Terraform will act on that attacker-chosen state.

### How to run it

1. `terraform init`
2. `terraform plan`
3. `terraform apply`

After `apply`, inspect the generated `terraform.tfstate` file in the Class 5 folder.
