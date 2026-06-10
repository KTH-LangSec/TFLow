package Cx

is_array(x) { type_name(x) == "array" }
is_object(x) { type_name(x) == "object" }

# Normalize provisioner to an array of objects.
prov_list(p) = out {
  is_array(p)
  out := p
}
prov_list(p) = out {
  is_object(p)
  out := [p]
}

CxPolicy[result] {
  doc := input.document[i]
  res := object.get(doc, "resource", {})

  # bind rt by iterating keys of res
  rt := object.keys(res)[_]
  rmap := res[rt]

  # bind rn by iterating keys of rmap
  rn := object.keys(rmap)[_]
  robj := rmap[rn]

  p := object.get(robj, "provisioner", null)
  p != null
  plist := prov_list(p)

  # bind k by iterating valid indices of plist
  k := numbers.range(0, count(plist) - 1)[_]
  pobj := plist[k]

  le := object.get(pobj, "remote-exec", null)
  le != null

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("resource.%s[%s].provisioner.remote-exec", [rt, rn]),
    "keyActualValue": "remote-exec provisioner present",
  }
}

