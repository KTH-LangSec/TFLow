
variable "B" {
  description = "Message received from the root module"
  type        = string
}

resource "null_resource" "run_local" {
  triggers = {
    message = var.B
  }

  provisioner "local-exec" {
    command = "echo ${self.triggers.message}"
  }
}


