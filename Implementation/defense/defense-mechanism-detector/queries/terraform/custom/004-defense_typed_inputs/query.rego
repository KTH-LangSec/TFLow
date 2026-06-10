package Cx

# D004 — Typed inputs.
# A defense fires for each `variable "name" { type = ... }` whose `type`
# attribute is present and is not the literal `any` catch-all.

CxPolicy[result] {
  doc := input.document[_]
  some name
  vobj := doc.variable[name]
  type_name(vobj) == "object"
  t := object.get(vobj, "type", null)
  t != null
  not is_any_type(t)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("variable[%s].type", [name]),
    "keyActualValue": "explicit type constraint",
    "issueType": "Presence",
    "keyExpectedValue": "Variable typed with non-`any` constraint"
  }
}

# any = catch-all; KICS may serialize it as the bare token "any" (string)
# or as the wrapped expression "${any}".
is_any_type(t) {
  type_name(t) == "string"
  s := trim_space(t)
  lower(s) == "any"
}
is_any_type(t) {
  type_name(t) == "string"
  s := trim_space(t)
  lower(s) == "${any}"
}
