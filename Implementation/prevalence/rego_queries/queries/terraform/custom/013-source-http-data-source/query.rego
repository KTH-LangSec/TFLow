package Cx

CxPolicy[result] {
  doc := input.document[_]
  data_blocks := object.get(doc, "data", {})
  instances := object.get(data_blocks, "http", {})
  name := object.keys(instances)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.http.%s", [name]),
    "keyActualValue": sprintf("data http %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "HTTP data source",
    "startLine": 0,
    "endLine": 0
  }
}
