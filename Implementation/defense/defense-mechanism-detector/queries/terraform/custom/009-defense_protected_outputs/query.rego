package Cx

# D009 — Protected outputs.
# A defense fires for each `output "name" { ... }` block whose body sets
# `sensitive = true` or `ephemeral = true`.

# sensitive = true
CxPolicy[result] {
  doc := input.document[_]
  some name
  oobj := doc.output[name]
  type_name(oobj) == "object"
  s := object.get(oobj, "sensitive", null)
  s == true

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output[%s].sensitive", [name]),
    "keyActualValue": "sensitive = true",
    "issueType": "Presence",
    "keyExpectedValue": "Sensitive output"
  }
}

# ephemeral = true (Terraform 1.10+)
CxPolicy[result] {
  doc := input.document[_]
  some name
  oobj := doc.output[name]
  type_name(oobj) == "object"
  e := object.get(oobj, "ephemeral", null)
  e == true

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output[%s].ephemeral", [name]),
    "keyActualValue": "ephemeral = true",
    "issueType": "Presence",
    "keyExpectedValue": "Ephemeral output"
  }
}
