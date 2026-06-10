package Cx

CxPolicy[result] {
  doc := input.document[_]
  vars := object.get(doc, "variable", {})
  name := object.keys(vars)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("variable.%s", [name]),
    "keyActualValue": sprintf("variable %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Variable declaration",
    "startLine": 0,
    "endLine": 0
  }
}