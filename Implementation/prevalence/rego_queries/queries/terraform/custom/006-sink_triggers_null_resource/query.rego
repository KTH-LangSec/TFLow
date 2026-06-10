package Cx

CxPolicy[result] {
  doc := input.document[i]
  res := object.get(doc, "resource", {})
  nr := object.get(res, "null_resource", {})
  count(nr) > 0

  some name
  obj := nr[name]
  triggers := object.get(obj, "triggers", null)
  triggers != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.null_resource[%s].triggers", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Avoid variable-driven triggers without validation",
    "keyActualValue": "null_resource.triggers present"
  }
}

CxPolicy[result] {
  doc := input.document[i]
  res := object.get(doc, "resource", {})
  nr := object.get(res, "null_resource", {})
  count(nr) > 0

  some name
  obj := nr[name]
  tr := object.get(obj, "triggers_replace", null)
  tr != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.null_resource[%s].triggers_replace", [name]),
    "keyActualValue": "null_resource.triggers_replace present"
  }
}
