package Cx

CxPolicy[result] {
  doc := input.document[i]
  data_block := object.get(doc, "data", {})
  external := object.get(data_block, "external", {})
  count(external) > 0

  some name
  external[name]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("data.external[%s]", [name]),
    "keyActualValue": "data.external present"
  }
}
