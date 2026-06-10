package Cx

CxPolicy[result] {
  doc := input.document[i]
  res := object.get(doc, "resource", {})
  lf := object.get(res, "local_file", {})
  count(lf) > 0

  some name
  lf[name]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.local_file[%s]", [name]),
    "keyActualValue": "local_file present"
  }
}
