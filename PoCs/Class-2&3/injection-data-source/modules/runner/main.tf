# Submodule pulls its own config using external data source
data "external" "module_input" {
  program = ["python3", "${path.module}/scripts/get_config.py"]
}

resource "null_resource" "run_local" {
  triggers = {
    message = data.external.module_input.result.message
  }

  provisioner "local-exec" {
    command = "echo '${self.triggers.message}'"
  }
}

output "retrieved_message" {
  value = data.external.module_input.result.message
}
