package Cx

# D010 — Protected variables.
# A defense fires for each `variable "name" { ... }` whose body sets
# `sensitive = true` or `ephemeral = true`.

# sensitive = true
CxPolicy[result] {
  doc := input.document[_]
  some name
  vobj := doc.variable[name]
  type_name(vobj) == "object"
  s := object.get(vobj, "sensitive", null)
  s == true

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("variable[%s].sensitive", [name]),
    "keyActualValue": "sensitive = true",
    "issueType": "Presence",
    "keyExpectedValue": "Sensitive variable"
  }
}

# ephemeral = true (Terraform 1.10+)
CxPolicy[result] {
  doc := input.document[_]
  some name
  vobj := doc.variable[name]
  type_name(vobj) == "object"
  e := object.get(vobj, "ephemeral", null)
  e == true

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("variable[%s].ephemeral", [name]),
    "keyActualValue": "ephemeral = true",
    "issueType": "Presence",
    "keyExpectedValue": "Ephemeral variable"
  }
}
