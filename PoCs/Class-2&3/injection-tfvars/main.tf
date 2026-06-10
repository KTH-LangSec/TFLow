terraform {
  required_version = ">= 1.3.0"
}

variable "A" {
  description = "Message passed to the submodule (comes from terraform.tfvars)"
  type        = string
}

module "runner" {
  source  = "./modules/runner"
  B = var.A
}
