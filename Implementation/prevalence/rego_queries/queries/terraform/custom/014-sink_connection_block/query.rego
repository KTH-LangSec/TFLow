package Cx

# Recursive walk: any "connection" block anywhere inside a resource
# subtree is flagged. This handles every KICS AST shape — provisioner as
# single object, as array, as flattened {type, command, connection}, or
# nested inside deeper constructs.
CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  # walk() yields [path, value] for every node; match any key "connection"
  # whose value is an object (exclude the string attribute
  # connection_string etc. by requiring object type).
  walk(robj, [path, value])
  count(path) > 0
  path[count(path) - 1] == "connection"
  type_name(value) == "object"

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].%s", [rt, rn, concat(".", [p | p := path[_]])]),
    "keyActualValue": "connection block present",
    "issueType": "Presence",
    "keyExpectedValue": "No connection block"
  }
}
