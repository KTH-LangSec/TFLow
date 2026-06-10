package Cx

module_output_regex := `\bmodule\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b`

CxPolicy[result] {
  doc := input.document[_]
  walk(doc, [path, value])
  is_string(value)
  re_match(module_output_regex, value)
  path_key := concat(".", [sprintf("%v", [p]) | p := path[_]])

  result := {
    "documentId": doc.id,
    "searchKey": path_key,
    "keyActualValue": value,
    "issueType": "Presence",
    "keyExpectedValue": "Module output reference",
    "startLine": 0,
    "endLine": 0
  }
}
