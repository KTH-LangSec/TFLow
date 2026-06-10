terraform {
  required_version = ">= 1.5.0"
}

variable "demo_secret" {
  description = "Secret-like value supplied from an input variable."
  type        = string
  default     = "class4-demo-secret-value"
  # sensitive   = true Fix leaking secrets to CLI and tfplan file 
}

resource "terraform_data" "artifact" {
  input = var.demo_secret
}

output "demo_secret" {
  description = "The value supplied through a variable and passed into a resource."
  value       = var.demo_secret
  # sensitive   = true
}

output "resource_input" {
  description = "Shows the resource sees the same secret value from the variable."
  value       = terraform_data.artifact.input
  # sensitive   = true
}

output "artifact_note" {
  description = "A note that shows why outputs and plan artifacts are security-sensitive."
  value       = "Any saved plan or CI artifact that contains this output can leak or be tampered with."
  # sensitive   = true
}
