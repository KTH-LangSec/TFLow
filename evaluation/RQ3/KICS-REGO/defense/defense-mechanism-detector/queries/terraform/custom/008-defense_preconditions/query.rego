package Cx

# D008 — Preconditions.
# A defense fires whenever a `precondition` block is present:
#   - inside `lifecycle { ... }` on a resource (Terraform 1.2+)
#   - inside `lifecycle { ... }` on a data source (Terraform 1.2+)
#   - directly inside an `output` block (Terraform 1.2+)

# resource-level lifecycle.precondition
CxPolicy[result] {
  doc := input.document[_]
  some rt, rn
  robj := doc.resource[rt][rn]
  lc := robj.lifecycle
  has_precondition(lc)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].lifecycle.precondition", [rt, rn]),
    "keyActualValue": "precondition present",
    "issueType": "Presence",
    "keyExpectedValue": "Lifecycle precondition"
  }
}

# data-level lifecycle.precondition
CxPolicy[result] {
  doc := input.document[_]
  some dt, dn
  dobj := doc.data[dt][dn]
  lc := dobj.lifecycle
  has_precondition(lc)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.%s[%s].lifecycle.precondition", [dt, dn]),
    "keyActualValue": "precondition present",
    "issueType": "Presence",
    "keyExpectedValue": "Lifecycle precondition"
  }
}

# output-level precondition
CxPolicy[result] {
  doc := input.document[_]
  some on
  oobj := doc.output[on]
  pc := oobj.precondition
  pc != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output[%s].precondition", [on]),
    "keyActualValue": "precondition present",
    "issueType": "Presence",
    "keyExpectedValue": "Output precondition"
  }
}

has_precondition(lc) {
  type_name(lc) == "object"
  lc.precondition
}
has_precondition(lc) {
  type_name(lc) == "array"
  some i
  type_name(lc[i]) == "object"
  lc[i].precondition
}
