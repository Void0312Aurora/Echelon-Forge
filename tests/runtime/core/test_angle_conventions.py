from __future__ import annotations

import math
import unittest

from python.runtime_bootstrap import ensure_repo_imports

from python.angles import (
  bearing_between_deg,
  bearing_deg,
  distance_m,
  heading_error_deg,
  wrap_heading_deg,
  wrap_signed_deg,
)


class WrapSignedDegTests(unittest.TestCase):
  def test_boundaries(self) -> None:
    self.assertEqual(wrap_signed_deg(0.0), 0.0)
    self.assertEqual(wrap_signed_deg(180.0), -180.0)
    self.assertEqual(wrap_signed_deg(-180.0), -180.0)
    self.assertEqual(wrap_signed_deg(179.5), 179.5)
    self.assertEqual(wrap_signed_deg(-181.0), 179.0)
    self.assertEqual(wrap_signed_deg(360.0), 0.0)
    self.assertEqual(wrap_signed_deg(-360.0), 0.0)
    self.assertEqual(wrap_signed_deg(540.0), -180.0)
    self.assertEqual(wrap_signed_deg(720.25), 0.25)

class WrapHeadingDegTests(unittest.TestCase):
  def test_boundaries(self) -> None:
    self.assertEqual(wrap_heading_deg(0.0), 0.0)
    self.assertEqual(wrap_heading_deg(360.0), 0.0)
    self.assertEqual(wrap_heading_deg(-90.0), 270.0)
    self.assertEqual(wrap_heading_deg(450.0), 90.0)
    self.assertEqual(wrap_heading_deg(-360.0), 0.0)
    self.assertEqual(wrap_heading_deg(719.5), 359.5)

class BearingTests(unittest.TestCase):
  def test_cardinal_directions(self) -> None:
    self.assertEqual(bearing_deg(0.0, 1.0), 0.0)
    self.assertEqual(bearing_deg(1.0, 0.0), 90.0)
    self.assertEqual(bearing_deg(0.0, -1.0), 180.0)
    self.assertEqual(bearing_deg(-1.0, 0.0), 270.0)
    self.assertAlmostEqual(bearing_deg(1.0, 1.0), 45.0, places=12)

  def test_zero_vector_maps_to_zero(self) -> None:
    self.assertEqual(bearing_deg(0.0, 0.0), 0.0)
    self.assertEqual(bearing_deg(-0.0, 0.0), 0.0)

  def test_bearing_non_finite_inputs(self) -> None:
    self.assertTrue(math.isnan(bearing_deg(float("nan"), 1.0)))
    self.assertTrue(math.isnan(bearing_deg(1.0, float("nan"))))
    for dx, dy, expected in (
      (float("inf"), 1.0, 90.0),
      (1.0, float("-inf"), 180.0),
      (float("inf"), float("inf"), 45.0),
    ):
      self.assertEqual(bearing_deg(dx, dy), expected)

  def test_bearing_between_matches_bearing_of_delta(self) -> None:
    self.assertEqual(bearing_between_deg(3.0, 4.0, 10.0, -2.0), bearing_deg(7.0, -6.0))
    self.assertEqual(bearing_between_deg(0.0, 0.0, 0.0, 5.0), 0.0)
    self.assertEqual(bearing_between_deg(2.0, 2.0, 2.0, 2.0), 0.0)

class DistanceTests(unittest.TestCase):
  def test_planar_distance(self) -> None:
    self.assertEqual(distance_m(0.0, 0.0, 3.0, 4.0), 5.0)
    self.assertEqual(distance_m(-3.0, -4.0, 0.0, 0.0), 5.0)
    self.assertEqual(distance_m(2.0, 2.0, 2.0, 2.0), 0.0)


class NonFiniteInputTests(unittest.TestCase):
  def test_non_finite_inputs_propagate_as_nan(self) -> None:
    for x in (float("nan"), float("inf"), float("-inf")):
      self.assertTrue(math.isnan(wrap_signed_deg(x)), f"x={x!r}")
      self.assertTrue(math.isnan(wrap_heading_deg(x)), f"x={x!r}")


class HeadingErrorTests(unittest.TestCase):
  def test_keeps_positive_half_turn_unlike_wrap_signed(self) -> None:
    # Key semantic split: the naval-screen error keeps +180.0, while the
    # signed wrap folds +180.0 to -180.0. Both are pinned so the two owner
    # functions can never be silently merged.
    self.assertEqual(heading_error_deg(270.0, 90.0), 180.0)
    self.assertEqual(wrap_signed_deg(270.0 - 90.0), -180.0)

  def test_shortest_signed_delta(self) -> None:
    self.assertEqual(heading_error_deg(10.0, 350.0), 20.0)
    self.assertEqual(heading_error_deg(350.0, 10.0), -20.0)
    self.assertEqual(heading_error_deg(0.0, 0.0), 0.0)
    self.assertEqual(heading_error_deg(90.0, 270.0), -180.0)

class JsonBoundaryTests(unittest.TestCase):
  def setUp(self) -> None:
    ensure_repo_imports()

  def test_optional_json_object_parsing(self) -> None:
    from gym_envs.scenario_loader.common import safe_json_dict_loads

    self.assertEqual(safe_json_dict_loads('{"value": 3}'), {"value": 3})
    for raw in (None, "", "not-json", "[]", "null", "1", "[" * 2000):
      with self.subTest(raw=raw):
        self.assertIsNone(safe_json_dict_loads(raw))

  def test_unexpected_string_conversion_failure_propagates(self) -> None:
    from gym_envs.scenario_loader.common import safe_json_dict_loads

    class BrokenString:
      def __str__(self):
        raise RuntimeError("string conversion failed")

    with self.assertRaisesRegex(RuntimeError, "string conversion failed"):
      safe_json_dict_loads(BrokenString())


class NavigationBoundaryTests(unittest.TestCase):
  def setUp(self) -> None:
    ensure_repo_imports()

  def test_naval_screen_bearing_keeps_fallback_for_degenerate_geometry(self) -> None:
    from gym_envs.scenario_loader.behavior_runtime import naval_screen

    self.assertEqual(naval_screen._bearing_deg(0.0, 0.0, 405.0), 45.0)
    self.assertEqual(naval_screen._bearing_deg(1.0e-12, -1.0e-12, 45.0), 45.0)
    self.assertEqual(naval_screen._bearing_deg(1.0, 0.0, 45.0), 90.0)

  def test_leader_tasking_positive_int_clamps_invalid_inputs(self) -> None:
    from python.rl.tasking.leader_tasking import _coerce_positive_int

    self.assertEqual(_coerce_positive_int(3), 3)
    self.assertEqual(_coerce_positive_int(0), 0)
    self.assertEqual(_coerce_positive_int(-2), 0)
    self.assertEqual(_coerce_positive_int("garbage"), 0)

  def test_zero_snap_wrap_variants_preserved(self) -> None:
    from python.tasking_contracts.air.execution.base_controller import wrap_deg as scripted_wrap_deg
    from tools.eval.eval_utils import wrap_deg as eval_wrap_deg

    for variant in (scripted_wrap_deg, eval_wrap_deg):
      self.assertEqual(variant(1.0e-10), 0.0)
      self.assertEqual(variant(360.0 - 1.0e-12), 0.0)
      self.assertEqual(variant(30.0), 30.0)
      self.assertEqual(variant(-190.0), 170.0)


if __name__ == "__main__":
  unittest.main()
