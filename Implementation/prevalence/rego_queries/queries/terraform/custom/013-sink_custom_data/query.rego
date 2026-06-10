package Cx

CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  cd := object.get(robj, "custom_data", null)
  cd != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].custom_data", [rt, rn]),
    "keyActualValue": "custom_data present",
    "issueType": "Presence",
    "keyExpectedValue": "No custom_data"
  }
}
