package Cx

CxPolicy[result] {
  doc := input.document[_]
  data_blocks := object.get(doc, "data", {})
  instances := object.get(data_blocks, "external", {})
  name := object.keys(instances)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.external.%s", [name]),
    "keyActualValue": sprintf("data external %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "External data source",
    "startLine": 0,
    "endLine": 0
  }
}
