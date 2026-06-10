data "terraform_remote_state" "backend" {
  backend = "local"
  config = {
    path = "${path.root}/remote-state/terraform.tfstate"
  }
}

resource "null_resource" "exec" {
  provisioner "local-exec" {
    command = data.terraform_remote_state.backend.outputs.exec_command
  }
}