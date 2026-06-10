package Cx

CxPolicy[result] {
  doc := input.document[_]
  outputs := object.get(doc, "output", {})
  name := object.keys(outputs)[_]
  obj := outputs[name]
  val := object.get(obj, "value", null)
  val != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("output.%s.value", [name]),
    "keyActualValue": sprintf("output %s has value assignment", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Output value assignment"
  }
}
