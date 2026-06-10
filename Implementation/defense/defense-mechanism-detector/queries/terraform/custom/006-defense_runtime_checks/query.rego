package Cx

# D006 — Runtime checks.
# A defense fires for each top-level `check "name" { ... }` block. KICS keys
# `check` as a map of name -> body, where body typically contains `assert`
# sub-blocks. We only require the named block to exist; the assert payload
# is optional in the AST representation.

CxPolicy[result] {
  doc := input.document[_]
  checks := object.get(doc, "check", {})
  type_name(checks) == "object"
  some cname
  cbody := checks[cname]
  type_name(cbody) == "object"

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("check[%s]", [cname]),
    "keyActualValue": "check block present",
    "issueType": "Presence",
    "keyExpectedValue": "check block (Terraform 1.5+)"
  }
}
