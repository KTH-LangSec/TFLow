
# These kinds are not extracted or transferred as another kind in graph
# module 
# remote_state_data_source (remote state is just data)
# data_external (data sources are still data)
# terraform_data (resource type, but still kind resource)
# log_artifact (abstract the artifacts )
# plugin_load_path (we don't need it )

SEMANTIC_ROLE_BY_KIND = {
    "variable": "symbol",
    "local": "symbol",
    "output": "symbol",
    "resource": "symbol",
    "data": "symbol",
    "ephemeral": "symbol",
    "module": "symbol",
    "provider_config": "control_plane",
    "backend_config": "control_plane",
    "terraform": "control_plane",
    "import": "control_plane",
    "moved": "control_plane",
    "removed": "control_plane",
    "check": "control_plane",
    "lifecycle": "control_plane",
    "precondition": "control_plane",
    "postcondition": "control_plane",
    "dynamic": "control_plane",
    "module_input": "reference", 
    "module_output": "reference",
    "remote_state_data_source": "reference",
    "builtin": "reference",
    "depends_on": "sink",
    "null_resource_triggers": "sink",
    "local_exec": "sink",
    "remote_exec": "sink",
    "data_external": "sink",
    "templatefile": "sink",
    "terraform_data": "sink",
    "custom_data": "sink", 
    "user_data": "sink",
    "provisioner": "sink",
    "connection": "sink",
    "file_input": "artifact",
    "tfstate_input": "artifact",
    "plan_artifact": "artifact",
    "log_artifact": "artifact",
    "policy_artifact": "artifact",
    "module_source": "artifact",
    "execution_context": "control_plane",
    "plugin_load_path": "control_plane",
    "attribute": "symbol",
    "assert": "control_plane",
}

SPECIAL_NESTED_KIND_BY_NAME = {
    "backend": "backend_config",
    "provider": "provider_config",
    "provisioner": "provisioner",
    "connection": "connection",
    "lifecycle": "lifecycle",
    "precondition": "precondition",
    "postcondition": "postcondition",
    "dynamic": "dynamic",
    "check": "check",
    "assert": "assert",
}

UNLABELED_NESTED_BLOCK_NAMES = {
    "assert",
    "connection",
    "lifecycle",
    "precondition",
    "postcondition",
}

SPECIAL_ATTRIBUTE_KIND_BY_NAME = {
    "depends_on": "depends_on",
    "triggers": "null_resource_triggers",
    "user_data": "user_data",
    "custom_data": "custom_data",
    "metadata_startup_script": "user_data",
    "plan": "plan_artifact",
    "policy": "policy_artifact",
    "state": "tfstate_input",
    "tfstate": "tfstate_input",
}


def semantic_role_for_kind(kind: str) -> str:
    return SEMANTIC_ROLE_BY_KIND.get(kind, "helper")
