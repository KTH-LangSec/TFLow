package Cx

CxPolicy[result] {
  doc := input.document[_]
  data_blocks := object.get(doc, "data", {})
  data_type := object.keys(data_blocks)[_]
  instances := data_blocks[data_type]
  name := object.keys(instances)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.%s.%s", [data_type, name]),
    "keyActualValue": sprintf("data %s %s", [data_type, name]),
    "issueType": "Presence",
    "keyExpectedValue": "Data source declaration",
    "startLine": 0,
    "endLine": 0
  }
}
