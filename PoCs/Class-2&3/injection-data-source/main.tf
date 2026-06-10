# providing input to submodule using external data source
# using Python script to retrieve data
terraform {
  required_version = ">= 1.3.0"
}

module "runner" {
  source = "./modules/runner"
}

output "retrieved_message" {
  value = module.runner.retrieved_message
}
