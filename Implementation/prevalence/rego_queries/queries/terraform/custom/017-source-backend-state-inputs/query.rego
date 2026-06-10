package Cx

tfstate_regex := `(?i)\.tfstate\b`

CxPolicy[result] {
  doc := input.document[_]
  terraform_block := object.get(doc, "terraform", {})
  is_object(terraform_block)
  backends := object.get(terraform_block, "backend", {})
  backend_type := object.keys(backends)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("terraform.backend.%s", [backend_type]),
    "keyActualValue": sprintf("backend %s", [backend_type]),
    "issueType": "Presence",
    "keyExpectedValue": "Backend configuration",
    "startLine": 0,
    "endLine": 0
  }
}

CxPolicy[result] {
  doc := input.document[_]
  terraform_list := object.get(doc, "terraform", [])
  is_array(terraform_list)
  terraform_block := terraform_list[_]
  is_object(terraform_block)
  backends := object.get(terraform_block, "backend", {})
  backend_type := object.keys(backends)[_]

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("terraform.backend.%s", [backend_type]),
    "keyActualValue": sprintf("backend %s", [backend_type]),
    "issueType": "Presence",
    "keyExpectedValue": "Backend configuration",
    "startLine": 0,
    "endLine": 0
  }
}

CxPolicy[result] {
  doc := input.document[_]
  walk(doc, [path, value])
  is_string(value)
  re_match(tfstate_regex, value)
  path_key := concat(".", [sprintf("%v", [p]) | p := path[_]])

  result := {
    "documentId": doc.id,
    "searchKey": path_key,
    "keyActualValue": value,
    "issueType": "Presence",
    "keyExpectedValue": "Tfstate reference",
    "startLine": 0,
    "endLine": 0
  }
}
