package Cx

# D003 — Vendored modules.
# A defense fires for each `module "name"` whose `source` is a local path
# (./..., ../..., '.', or '..'). Local paths are the strongest supply-chain
# posture because the module is fetched from inside the repo at init time.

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

CxPolicy[result] {
  doc := input.document[_]
  some name
  mobj := doc.module[name]
  type_name(mobj) == "object"
  src := object.get(mobj, "source", null)
  type_name(src) == "string"
  is_local_path(src)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("module[%s].source", [name]),
    "keyActualValue": sprintf("source = %q", [src]),
    "issueType": "Presence",
    "keyExpectedValue": "Local-path (vendored) module source"
  }
}
