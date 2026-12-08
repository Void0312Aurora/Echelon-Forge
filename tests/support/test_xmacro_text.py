"""X-macro expansion must preserve field and following-code boundaries."""

from __future__ import annotations

import re

from tests.support.xmacro_text import expand_binding_field_incs
from tests.support.xmacro_text import expand_header_field_incs


# A real, already-macro-owned .inc fragment with exactly two fields
# (world_index, entity_id) -- small and stable enough to use as read-only
# fixture input without inventing a new schema/generated artifact.
_ENTITY_REF_INC = "runtime/contracts/detail/engagement/engagement_entity_ref.inc"


def _strict_struct_body(text: str, struct_name: str) -> str:
  # Deliberately the *strict* form (no "?" after "\n"): this is the form
  # that skips past a struct whose expansion still glues its last field to
  # "};". A test using this helper is only meaningful if it fails on the
  # pre-fix helper and passes on the fixed one.
  pattern = rf"\bstruct\s+{re.escape(struct_name)}\b[^{{;]*\{{(?P<body>.*?)\n\}};"
  match = re.search(pattern, text, flags=re.DOTALL)
  assert match is not None, f"{struct_name} did not match the strict closing-brace form"
  return match.group("body")


def test_header_expansion_preserves_consecutive_fields_and_neighbor_boundaries() -> None:
  header = (
    "struct MacroProbe {\n"
    f'#include "{_ENTITY_REF_INC}"\n'
    f'#include "{_ENTITY_REF_INC}"\n'
    "};\n"
    "struct Neighbor {\nstd::string neighbor_marker;\n};\n"
  )
  expanded = expand_header_field_incs(header)
  body = _strict_struct_body(expanded, "MacroProbe")
  assert "#include" not in expanded
  assert body.count("std::uint64_t world_index = 0;") == 2
  assert "entity_id = 0;\nstd::uint64_t world_index = 0;" in body
  assert "neighbor_marker" not in body
  assert "neighbor_marker" in _strict_struct_body(expanded, "Neighbor")


def test_expand_binding_field_incs_preserves_newline_before_following_code() -> None:
  bindings = (
    "engagement_entity_ref_class.def_rw(#name, &EngagementEntityRef::name);\n"
    f'#include "{_ENTITY_REF_INC}"\n'
    "#undef EF_ENGAGEMENT_ENTITY_REF_FIELD\n"
  )

  expanded = expand_binding_field_incs(bindings)

  assert "#include" not in expanded
  assert '"world_index"\n"entity_id"\n#undef' in expanded
  assert '"entity_id"#undef' not in expanded
