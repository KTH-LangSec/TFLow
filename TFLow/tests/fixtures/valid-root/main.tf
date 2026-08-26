terraform {
  required_version = ">= 1.5.0"
}

variable "input" {
  type = string

  validation {
    condition     = length(var.input) > 0
    error_message = "input must not be empty"
  }
}

variable "command" {
  type = string
}

locals {
  normalized = upper(var.input)
}

resource "terraform_data" "source" {
  input = local.normalized
}

resource "terraform_data" "ordered" {
  input      = "constant"
  depends_on = [terraform_data.source]
}

resource "terraform_data" "runner" {
  input            = local.normalized
  triggers_replace = [var.input]

  provisioner "local-exec" {
    command = var.command
  }

  lifecycle {
    precondition {
      condition     = length(var.input) > 0
      error_message = "input must not be empty"
    }
  }
}

module "child" {
  source = "./child"
  value  = local.normalized
}

check "child_output" {
  assert {
    condition     = length(module.child.value) > 0
    error_message = "child output must not be empty"
  }
}

output "value" {
  value = module.child.value
}
