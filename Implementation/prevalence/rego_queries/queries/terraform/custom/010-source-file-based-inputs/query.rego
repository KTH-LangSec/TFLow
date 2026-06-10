package Cx

file_fn_regex := `(?i)\b(file|templatefile|jsondecode|yamldecode|csvdecode|filebase64|filemd5|filesha1|filesha256|filesha512|fileexists|filebase64sha256|filebase64sha512)\s*\(`

CxPolicy[result] {
  doc := input.document[_]
  walk(doc, [path, value])
  is_string(value)
  re_match(file_fn_regex, value)
  path_key := concat(".", [sprintf("%v", [p]) | p := path[_]])

  result := {
    "documentId": doc.id,
    "searchKey": path_key,
    "keyActualValue": value,
    "issueType": "Presence",
    "keyExpectedValue": "File-based input function",
    "startLine": 0,
    "endLine": 0
  }
}
