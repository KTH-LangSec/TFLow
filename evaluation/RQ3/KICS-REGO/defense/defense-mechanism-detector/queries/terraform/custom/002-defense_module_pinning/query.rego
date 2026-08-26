package Cx

# D002 — Module pinning.
# A defense fires for each `module "name"` block that references an external
# source (registry, http, or git) AND supplies a version pin:
#   * `version = "..."` attribute (registry-style modules), or
#   * `?ref=...` / `?rev=...` query string in a git source URL.

is_local_path(src) {
  startswith(src, "./")
}
is_local_path(src) {
  startswith(src, "../")
}
is_local_path(src) {
  src == "."
}
is_local_path(src) {
  src == ".."
}

is_git_pinned(src) {
  contains(src, "?ref=")
}
is_git_pinned(src) {
  contains(src, "?rev=")
}
is_git_pinned(src) {
  contains(src, "&ref=")
}
is_git_pinned(src) {
  contains(src, "&rev=")
}

# (a) version-attribute pin on a non-local source
CxPolicy[result] {
  doc := input.document[_]
  some name
  mobj := doc.module[name]
  type_name(mobj) == "object"
  src := object.get(mobj, "source", null)
  type_name(src) == "string"
  not is_local_path(src)
  ver := object.get(mobj, "version", null)
  type_name(ver) == "string"
  count(trim_space(ver)) > 0

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module[%s].version", [name]),
    "keyActualValue": sprintf("version = %q", [ver]),
    "issueType": "Presence",
    "keyExpectedValue": "Module pinned to a specific version"
  }
}

# (b) ?ref= / ?rev= revision pin baked into a git source URL
CxPolicy[result] {
  doc := input.document[_]
  some name
  mobj := doc.module[name]
  type_name(mobj) == "object"
  src := object.get(mobj, "source", null)
  type_name(src) == "string"
  not is_local_path(src)
  is_git_pinned(src)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module[%s].source", [name]),
    "keyActualValue": sprintf("source = %q", [src]),
    "issueType": "Presence",
    "keyExpectedValue": "Module pinned via ?ref/?rev in source URL"
  }
}
