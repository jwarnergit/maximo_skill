"""Tests for the F-01/F-02 fixes: no tool input interpolated into JavaScript."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from screens import controls


class FakePage:
    def __init__(self, checked=False, click_result=True):
        self.checked = checked
        self.click_result = click_result
        self.evaluate_calls = []
        self.clicks = []

    def evaluate(self, expr, *args):
        self.evaluate_calls.append((expr, args))
        if "el.checked" in expr:
            return self.checked
        return self.click_result

    def click(self, selector):
        self.clicks.append(selector)


class AnimationIdTests(unittest.TestCase):
    def test_accepts_numeric_id(self):
        self.assertEqual(controls.validate_animation_id("12345"), "12345")
        self.assertEqual(controls.validate_animation_id(12345), "12345")

    def test_rejects_injection_attempts(self):
        for bad in (
            "1' or '1'='1",
            "1); alert(1)//",
            "1'}; fetch('//evil'); ('",
            "1%27",
            "",
            "abc",
            "1 2",
        ):
            with self.assertRaises(ValueError, msg=bad):
                controls.validate_animation_id(bad)

    def test_select_animation_rejects_before_touching_page(self):
        page = FakePage()
        with self.assertRaises(ValueError):
            controls.select_animation(page, "1' or '1'='1")
        self.assertEqual(page.evaluate_calls, [])


class ControlArgumentTests(unittest.TestCase):
    def test_checkbox_passes_name_as_argument(self):
        page = FakePage(checked=False)
        controls.set_checkbox(page, "mirror", True)
        expr, args = page.evaluate_calls[0]
        self.assertEqual(args, ("mirror",))
        self.assertNotIn("mirror", expr)  # name not baked into the script
        self.assertEqual(len(page.clicks), 1)
        self.assertIn("mirror", page.clicks[0])

    def test_slider_passes_name_and_value_as_arguments(self):
        page = FakePage()
        controls.set_slider(page, "trim", 42)
        expr, args = page.evaluate_calls[0]
        self.assertEqual(args, ("trim", 42))
        self.assertNotIn("trim", expr)

    def test_slider_coerces_to_int(self):
        page = FakePage()
        controls.set_slider(page, "trim", "7")
        self.assertEqual(page.evaluate_calls[0][1], ("trim", 7))

    def test_invalid_param_name_rejected(self):
        page = FakePage()
        with self.assertRaises(ValueError):
            controls.set_checkbox(page, "mirror'; alert(1)//", True)
        self.assertEqual(page.evaluate_calls, [])


if __name__ == "__main__":
    unittest.main()
