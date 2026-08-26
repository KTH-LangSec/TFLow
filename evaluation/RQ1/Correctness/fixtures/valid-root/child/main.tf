variable "value" {
  type = string
}

locals {
  forwarded = var.value
}

output "value" {
  value = local.forwarded
}
