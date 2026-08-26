package Cx

# D007 — Destruction guards.
# A defense fires for every `resource "type" "name" { lifecycle { prevent_destroy = true } }`.
# KICS may serialize `lifecycle` as either an object (single block) or an
# array of objects (multiple `lifecycle` blocks merged); both are handled.

CxPolicy[result] {
  doc := input.document[_]
  some rt, rn
  robj := doc.resource[rt][rn]
  lc := robj.lifecycle
  has_prevent_destroy(lc)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].lifecycle.prevent_destroy", [rt, rn]),
    "keyActualValue": "prevent_destroy = true",
    "issueType": "Presence",
    "keyExpectedValue": "prevent_destroy hardening"
  }
}

has_prevent_destroy(lc) {
  type_name(lc) == "object"
  lc.prevent_destroy == true
}
has_prevent_destroy(lc) {
  type_name(lc) == "array"
  some i
  type_name(lc[i]) == "object"
  lc[i].prevent_destroy == true
}
