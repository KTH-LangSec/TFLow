package Cx

# depends_on in resource blocks
CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  dep := object.get(robj, "depends_on", null)
  dep != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].depends_on", [rt, rn]),
    "keyActualValue": "depends_on present",
    "issueType": "Presence",
    "keyExpectedValue": "No explicit depends_on"
  }
}

# depends_on in module blocks
CxPolicy[result] {
  doc := input.document[_]
  modules := object.get(doc, "module", {})
  mn := object.keys(modules)[_]
  mobj := modules[mn]

  dep := object.get(mobj, "depends_on", null)
  dep != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module.%s.depends_on", [mn]),
    "keyActualValue": "depends_on present in module",
    "issueType": "Presence",
    "keyExpectedValue": "No explicit depends_on"
  }
}

# depends_on in data blocks (valid since Terraform 0.13)
CxPolicy[result] {
  doc := input.document[_]
  data := object.get(doc, "data", {})
  dt := object.keys(data)[_]
  dmap := data[dt]
  dn := object.keys(dmap)[_]
  dobj := dmap[dn]

  dep := object.get(dobj, "depends_on", null)
  dep != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.%s[%s].depends_on", [dt, dn]),
    "keyActualValue": "depends_on present in data source",
    "issueType": "Presence",
    "keyExpectedValue": "No explicit depends_on"
  }
}

# depends_on in output blocks (valid since Terraform 0.13)
CxPolicy[result] {
  doc := input.document[_]
  outs := object.get(doc, "output", {})
  on := object.keys(outs)[_]
  oobj := outs[on]

  dep := object.get(oobj, "depends_on", null)
  dep != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output.%s.depends_on", [on]),
    "keyActualValue": "depends_on present in output",
    "issueType": "Presence",
    "keyExpectedValue": "No explicit depends_on"
  }
}
