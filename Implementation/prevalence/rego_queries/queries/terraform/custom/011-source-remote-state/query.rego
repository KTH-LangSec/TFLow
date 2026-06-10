package Cx

CxPolicy[result] {
  doc := input.document[_]
  data_blocks := object.get(doc, "data", {})
  instances := object.get(data_blocks, "terraform_remote_state", {})
  name := object.keys(instances)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.terraform_remote_state.%s", [name]),
    "keyActualValue": sprintf("data terraform_remote_state %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Remote state data source",
    "startLine": 0,
    "endLine": 0
  }
}
