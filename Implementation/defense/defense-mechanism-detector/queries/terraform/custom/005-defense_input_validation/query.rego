package Cx

# D005 — Input validation.
# A defense fires for each `variable "name" { validation { ... } }` block.
# KICS represents `validation` as either a single object (one block) or
# an array of objects (multiple blocks); both are accepted.

CxPolicy[result] {
  doc := input.document[_]
  some name
  vobj := doc.variable[name]
  type_name(vobj) == "object"
  val := object.get(vobj, "validation", null)
  val != null
  has_validation_payload(val)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("variable[%s].validation", [name]),
    "keyActualValue": "validation block present",
    "issueType": "Presence",
    "keyExpectedValue": "Variable validation block"
  }
}

has_validation_payload(v) {
  type_name(v) == "object"
}
has_validation_payload(v) {
  type_name(v) == "array"
  count(v) > 0
}
