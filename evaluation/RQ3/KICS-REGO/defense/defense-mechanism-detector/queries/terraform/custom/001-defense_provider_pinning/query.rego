package Cx

# D001 — Provider pinning.
# Target (unchanged): exact-version constraint on a provider declared in
# `terraform { required_providers { ... } }`. An "exact pin" is a constraint
# that names exactly one version, regardless of how the user wrote it:
#   - bare semver:                "5.13.0"
#   - explicit equality:          "= 5.13.0"   "=5.13.0"
#   - 2-component bare:           "5.13"
#   - 2-component equality:       "= 5.13"
#   - exact with pre-release:     "5.13.0-rc.1"  "= 5.13.0-beta+build.7"
# We exclude any constraint that contains a range/wildcard operator
# (>=, >, <=, <, ~>, !=, *) or a list of constraints (commas).
#
# Both block layouts are accepted:
#   required_providers { aws = { source = "...", version = "5.13.0" } }   # long
#   required_providers { aws = "5.13.0" }                                  # short
# regardless of whether KICS serializes `terraform` and `required_providers`
# as objects or as arrays. KICS occasionally wraps a literal string in the
# HCL interpolation envelope `${...}`; we strip it before matching.

# ---- helpers ------------------------------------------------------------

# Strip a single layer of `${...}` if present (defensive — KICS-build dependent).
unwrap(s) = u {
  type_name(s) == "string"
  startswith(s, "${")
  endswith(s, "}")
  u := trim_suffix(trim_prefix(s, "${"), "}")
}
unwrap(s) = s {
  type_name(s) == "string"
  not startswith(s, "${")
}

# Positive match: a constraint that names exactly one version.
# (Optional whitespace, optional '=' operator, then 2- or 3-component
#  semver, with optional pre-release/build metadata.)
exact_re_3 := `^\s*=?\s*[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.+-]+)?\s*$`
exact_re_2 := `^\s*=?\s*[0-9]+\.[0-9]+\s*$`

is_exact(v) {
  type_name(v) == "string"
  s := unwrap(v)
  regex.match(exact_re_3, s)
}
is_exact(v) {
  type_name(v) == "string"
  s := unwrap(v)
  regex.match(exact_re_2, s)
}

# Extract the `terraform` block(s), regardless of object/array shape.
extract_tf_objs(doc) = objs {
  tf := object.get(doc, "terraform", null)
  tf != null
  type_name(tf) == "object"
  objs := [tf]
}
extract_tf_objs(doc) = objs {
  tf := object.get(doc, "terraform", null)
  tf != null
  type_name(tf) == "array"
  objs := tf
}

# Extract `required_providers` block(s), regardless of object/array shape.
extract_rp_objs(tfobj) = objs {
  rp := object.get(tfobj, "required_providers", null)
  rp != null
  type_name(rp) == "object"
  objs := [rp]
}
extract_rp_objs(tfobj) = objs {
  rp := object.get(tfobj, "required_providers", null)
  rp != null
  type_name(rp) == "array"
  objs := rp
}

# ---- rules --------------------------------------------------------------

# Long form: required_providers.<alias> = { source = "...", version = "x.y.z" }
CxPolicy[result] {
  doc := input.document[_]
  tfs := extract_tf_objs(doc)
  some i
  tfobj := tfs[i]
  type_name(tfobj) == "object"
  rps := extract_rp_objs(tfobj)
  some j
  rp := rps[j]
  type_name(rp) == "object"
  some alias
  entry := rp[alias]
  type_name(entry) == "object"
  ver := object.get(entry, "version", null)
  is_exact(ver)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("terraform.required_providers.%s.version", [alias]),
    "keyActualValue": sprintf("version = %q", [ver]),
    "issueType": "Presence",
    "keyExpectedValue": "Exact provider-version pin"
  }
}

# Short form: required_providers.<alias> = "x.y.z"
CxPolicy[result] {
  doc := input.document[_]
  tfs := extract_tf_objs(doc)
  some i
  tfobj := tfs[i]
  type_name(tfobj) == "object"
  rps := extract_rp_objs(tfobj)
  some j
  rp := rps[j]
  type_name(rp) == "object"
  some alias
  entry := rp[alias]
  is_exact(entry)

  result := {
    "documentId": doc.id,
    "searchKey": sprintf("terraform.required_providers.%s", [alias]),
    "keyActualValue": sprintf("%q", [entry]),
    "issueType": "Presence",
    "keyExpectedValue": "Exact provider-version pin"
  }
}
