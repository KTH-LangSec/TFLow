package Cx

# D011 — Ephemeral state boundaries.
# A defense fires for any of:
#   (a) top-level `ephemeral "type" "name" { ... }` blocks (Terraform 1.10+)
#   (b) write-only arguments inside resource bodies, recognised by an
#       attribute name ending in `_wo` or `_write_only` (Terraform 1.11+).
# Both mechanisms exclude their value from plan and state.

# (a) ephemeral block
CxPolicy[result] {
  doc := input.document[_]
  eph := object.get(doc, "ephemeral", {})
  type_name(eph) == "object"
  some etype
  emap := eph[etype]
  type_name(emap) == "object"
  some ename
  emap[ename]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("ephemeral.%s.%s", [etype, ename]),
    "keyActualValue": "ephemeral block present",
    "issueType": "Presence",
    "keyExpectedValue": "Ephemeral resource (no persistence)"
  }
}

# (b) write-only argument inside a resource body
CxPolicy[result] {
  doc := input.document[_]
  some rt, rn
  robj := doc.resource[rt][rn]
  type_name(robj) == "object"
  some attr
  robj[attr]
  is_write_only_attr(attr)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].%s", [rt, rn, attr]),
    "keyActualValue": "write-only argument present",
    "issueType": "Presence",
    "keyExpectedValue": "Write-only resource argument"
  }
}

is_write_only_attr(attr) {
  type_name(attr) == "string"
  endswith(attr, "_wo")
}
is_write_only_attr(attr) {
  type_name(attr) == "string"
  endswith(attr, "_write_only")
}
