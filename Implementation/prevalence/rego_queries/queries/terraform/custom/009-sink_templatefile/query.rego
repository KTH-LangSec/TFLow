package Cx

# Detect templatefile() calls in any resource attribute value.
# KICS renders templatefile(...) as a string containing "templatefile(" in the AST.

CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  key := object.keys(robj)[_]
  val := robj[key]
  is_string(val)
  contains(val, "templatefile(")

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].%s", [rt, rn, key]),
    "keyActualValue": "templatefile() call present",
    "issueType": "Presence",
    "keyExpectedValue": "No templatefile usage"
  }
}

# Detect templatefile in locals
CxPolicy[result] {
  doc := input.document[_]
  locals := object.get(doc, "locals", {})
  key := object.keys(locals)[_]
  val := locals[key]
  is_string(val)
  contains(val, "templatefile(")

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("locals.%s", [key]),
    "keyActualValue": "templatefile() call in locals",
    "issueType": "Presence",
    "keyExpectedValue": "No templatefile usage"
  }
}

# Detect templatefile in module arguments
CxPolicy[result] {
  doc := input.document[_]
  modules := object.get(doc, "module", {})
  mn := object.keys(modules)[_]
  mobj := modules[mn]
  key := object.keys(mobj)[_]
  val := mobj[key]
  is_string(val)
  contains(val, "templatefile(")

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module.%s.%s", [mn, key]),
    "keyActualValue": "templatefile() call in module argument",
    "issueType": "Presence",
    "keyExpectedValue": "No templatefile usage"
  }
}

# Detect templatefile in output values
CxPolicy[result] {
  doc := input.document[_]
  outputs := object.get(doc, "output", {})
  on := object.keys(outputs)[_]
  oobj := outputs[on]
  val := object.get(oobj, "value", "")
  is_string(val)
  contains(val, "templatefile(")

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output.%s.value", [on]),
    "keyActualValue": "templatefile() call in output value",
    "issueType": "Presence",
    "keyExpectedValue": "No templatefile usage"
  }
}
