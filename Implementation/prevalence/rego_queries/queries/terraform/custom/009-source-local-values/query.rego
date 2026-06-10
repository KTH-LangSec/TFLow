package Cx

CxPolicy[result] {
  doc := input.document[_]
  locals_obj := object.get(doc, "locals", {})
  is_object(locals_obj)
  name := object.keys(locals_obj)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("locals.%s", [name]),
    "keyActualValue": sprintf("local %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Local value declaration",
    "startLine": 0,
    "endLine": 0
  }
}

CxPolicy[result] {
  doc := input.document[_]
  locals_list := object.get(doc, "locals", [])
  is_array(locals_list)
  entry := locals_list[_]
  is_object(entry)
  name := object.keys(entry)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("locals.%s", [name]),
    "keyActualValue": sprintf("local %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Local value declaration",
    "startLine": 0,
    "endLine": 0
  }
}
