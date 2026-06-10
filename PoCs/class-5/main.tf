terraform {
  required_version = ">= 1.5.0"

  backend "local" {
    path = "terraform.tfstate"
  }

  required_providers {
    tfcoremock = {
      source  = "hashicorp/tfcoremock"
      version = "0.4.0"
    }
  }
}

provider "tfcoremock" {}

variable "state_secret" {
  description = "A secret-like value."
  type        = string
  default     = "demo-state-secret-value-42"
  sensitive   = true
}

resource "tfcoremock_simple_resource" "r0" {
  string = "r0"
}

resource "tfcoremock_simple_resource" "r1" {
  string     = "r1-${var.state_secret}"
  depends_on = [tfcoremock_simple_resource.r0]
}

resource "tfcoremock_simple_resource" "r2" {
  string = "r2"
}

resource "terraform_data" "backend_marker" {
  input = {
    note       = "This value is persisted by the backend-managed state file."
    secret_ref = var.state_secret
  }
}

output "state_secret_reference" {
  description = "A sensitive output that mirrors the secret stored in state."
  value       = var.state_secret
  sensitive   = true
}

output "backend_path" {
  description = "The local backend path used to persist the Terraform state."
  value       = "terraform.tfstate"
}