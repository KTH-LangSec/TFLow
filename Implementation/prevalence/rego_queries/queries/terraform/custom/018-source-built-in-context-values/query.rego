package Cx

context_value_regex := `(?i)\bterraform\.workspace\b|\bpath\.(module|root|cwd)\b|\btimestamp\s*\(`

CxPolicy[result] {
  doc := input.document[_]
  walk(doc, [path, value])
  is_string(value)
  re_match(context_value_regex, value)
  path_key := concat(".", [sprintf("%v", [p]) | p := path[_]])

  result := {
    "documentId": doc.id,
    "searchKey": path_key,
    "keyActualValue": value,
    "issueType": "Presence",
    "keyExpectedValue": "Built-in context value",
    "startLine": 0,
    "endLine": 0
  }
}
