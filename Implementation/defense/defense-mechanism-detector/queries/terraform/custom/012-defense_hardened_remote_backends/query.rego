package Cx

# D012 — Hardened remote backends.
# A defense fires for each `terraform { backend "<type>" { <cfg> } }` whose
# <type> is a remote backend AND whose <cfg> exhibits an encryption or
# transport hardening property:
#   s3:        encrypt = true, kms_key_id, sse_customer_key
#   gcs:       encryption_key
#   azurerm:   key_vault_key_id, use_msi, use_azuread_auth
#   oss:       encrypt = true
#   cos:       encrypt = true
#   remote:    Terraform Cloud / HCP — always TLS + at-rest encryption
#   http:      address starts with "https://"
#   pg:        sslmode != "disable"
# Other remote backends (kubernetes, consul, etcd, etcdv3) are accepted as
# remote-only without further hardening evidence.

extract_tf_objs(doc) = objs {
  tf := object.get(doc, "terraform", null)
  tf != null
  type_name(tf) == "object"
  objs := [tf]
}
extract_tf_objs(doc) = objs {
  tf := object.get(doc, "terraform", null)
  tf != null
  type_name(tf) == "array"
  objs := tf
}

remote_backends := {"s3", "gcs", "azurerm", "remote", "http", "oss", "cos",
                    "kubernetes", "pg", "consul", "etcd", "etcdv3"}

is_hardened(cfg, "s3") {
  object.get(cfg, "encrypt", false) == true
}
is_hardened(cfg, "s3") {
  object.get(cfg, "kms_key_id", null) != null
}
is_hardened(cfg, "s3") {
  object.get(cfg, "sse_customer_key", null) != null
}
is_hardened(cfg, "gcs") {
  object.get(cfg, "encryption_key", null) != null
}
is_hardened(cfg, "azurerm") {
  object.get(cfg, "key_vault_key_id", null) != null
}
is_hardened(cfg, "azurerm") {
  object.get(cfg, "use_msi", false) == true
}
is_hardened(cfg, "azurerm") {
  object.get(cfg, "use_azuread_auth", false) == true
}
is_hardened(cfg, "oss") {
  object.get(cfg, "encrypt", false) == true
}
is_hardened(cfg, "cos") {
  object.get(cfg, "encrypt", false) == true
}
is_hardened(_, "remote") = true        # Terraform Cloud / HCP
is_hardened(_, "kubernetes") = true    # in-cluster encrypted etcd assumed
is_hardened(_, "consul") = true        # consul ACL/TLS assumed
is_hardened(_, "etcd") = true
is_hardened(_, "etcdv3") = true
is_hardened(cfg, "http") {
  addr := object.get(cfg, "address", "")
  startswith(addr, "https://")
}
is_hardened(cfg, "pg") {
  m := object.get(cfg, "sslmode", null)
  type_name(m) == "string"
  m != "disable"
}

CxPolicy[result] {
  doc := input.document[_]
  objs := extract_tf_objs(doc)
  some i
  tfobj := objs[i]
  type_name(tfobj) == "object"
  backend := object.get(tfobj, "backend", null)
  backend != null
  type_name(backend) == "object"
  some btype
  cfg := backend[btype]
  remote_backends[btype]
  type_name(cfg) == "object"
  is_hardened(cfg, btype)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("terraform.backend.%s", [btype]),
    "keyActualValue": sprintf("hardened remote backend: %s", [btype]),
    "issueType": "Presence",
    "keyExpectedValue": "Remote backend with encryption / hardening"
  }
}
