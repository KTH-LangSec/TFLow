package Cx

CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  ud := object.get(robj, "user_data", null)
  ud != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].user_data", [rt, rn]),
    "keyActualValue": "user_data present",
    "issueType": "Presence",
    "keyExpectedValue": "No user_data"
  }
}

# user_data_base64
CxPolicy[result] {
  doc := input.document[_]
  res := object.get(doc, "resource", {})
  rt := object.keys(res)[_]
  rmap := res[rt]
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  ud := object.get(robj, "user_data_base64", null)
  ud != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].user_data_base64", [rt, rn]),
    "keyActualValue": "user_data_base64 present",
    "issueType": "Presence",
    "keyExpectedValue": "No user_data_base64"
  }
}
