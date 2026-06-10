package Cx

CxPolicy[result] {
  doc := input.document[_]
  modules := object.get(doc, "module", {})
  name := object.keys(modules)[_]
  mod := modules[name]
  is_object(mod)
  source := object.get(mod, "source", null)
  source != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module.%s.source", [name]),
    "keyActualValue": sprintf("module %s source", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Module source attribute",
    "startLine": 0,
    "endLine": 0
  }
}

CxPolicy[result] {
  doc := input.document[_]
  modules := object.get(doc, "module", {})
  name := object.keys(modules)[_]
  mod_list := modules[name]
  is_array(mod_list)
  mod := mod_list[_]
  is_object(mod)
  source := object.get(mod, "source", null)
  source != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module.%s.source", [name]),
    "keyActualValue": sprintf("module %s source", [name]),
    "issueType": "Presence",
    "keyExpectedValue": "Module source attribute",
    "startLine": 0,
    "endLine": 0
  }
}
