package Cx

CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  script := object.get(robj, "metadata_startup_script", null)
  script != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].metadata_startup_script", [rt, rn]),
    "keyActualValue": "metadata_startup_script present",
    "issueType": "Presence",
    "keyExpectedValue": "No metadata_startup_script"
  }
}
