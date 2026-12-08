from __future__ import annotations

import pytest

from tests.architecture.structural_boundaries.helpers import *


pytestmark = pytest.mark.static_check


def test_structured_air_effects_do_not_write_rl_score_authority() -> None:
  text = _text(DEFAULT_EFFECTS_MODEL)
  legacy_text = _text(DEFAULT_EFFECTS_LEGACY_DETAIL)
  air_platform_text = _text(DEFAULT_EFFECTS_AIR_DOMAIN)
  routing_text = _text(DEFAULT_EFFECTS_DOMAIN_ROUTING_DETAIL)

  assert re.search(
    r"if\s*\(\s*hp\s*&&\s*!structured_domain_target\s*&&\s*"
    r"apply_legacy_health_damage\s*\(",
    text,
  ), (
    "legacy HP/Score damage must stay behind the non-structured-domain gate "
    "in DefaultEffectsModel"
  )
  assert "score->" not in text

  legacy_block = _extract_function_block(
    legacy_text,
    "bool apply_legacy_health_damage(",
  )
  assert "score->total_reward" in legacy_block
  assert "score->hits_landed" in legacy_block
  assert "score->kills_confirmed" in legacy_block

  assert "route_default_effects_target_domain(" in routing_text
  assert "DefaultEffectsTargetDomain::NavalPlaceholder" in routing_text
  assert "DefaultEffectsTargetDomain::GroundPlaceholder" in routing_text

  structured_block = _extract_function_block(
    air_platform_text,
    "inline bool resolve_default_effects_air_domain_consequences(",
  )
  assert "platform_damage && structured_air_target && scratch.structure_hit" in (
    structured_block
  )
  assert "score->" not in structured_block
  assert "Score*" not in structured_block
