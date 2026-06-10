package Cx

CxPolicy[result] {
  doc := input.document[_]
  providers := object.get(doc, "provider", {})
  name := object.keys(providers)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("provider.%s", [name]),
    "keyActualValue": sprintf("provider %s", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Provider configuration block",
    "startLine": 0,
    "endLine": 0
  }
}
