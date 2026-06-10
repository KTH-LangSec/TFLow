variable "command" {
  type    = string
  default = "whoami"
}

output "exec_command" {
  value = var.command
}