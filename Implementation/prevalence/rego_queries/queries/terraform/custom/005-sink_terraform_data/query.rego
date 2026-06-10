package Cx

CxPolicy[result] {
  doc := input.document[i]
  res := object.get(doc, "resource", {})
  td := object.get(res, "terraform_data", {})
  count(td) > 0

  some name
  td[name]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.terraform_data[%s]", [name]),
    "keyActualValue": "terraform_data present"
  }
}
