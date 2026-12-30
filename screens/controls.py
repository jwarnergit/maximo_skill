"""Browser-control helpers for animation selection and parameter changes.

Deliberately free of BeautifulSoup so the argument-handling logic can be
unit-tested without installing the project's parsing dependencies.
"""

import re

ANIMATION_ID_RE = re.compile(r"^\d+$")
PARAM_NAME_RE = re.compile(r"^[a-z-]+$")


def validate_animation_id(anim_id: str | int) -> str:
    """Return a numeric animation id or raise.

    Confining ids to digits keeps caller input from becoming JavaScript (F-01).
    """
    if not ANIMATION_ID_RE.fullmatch(str(anim_id)):
        raise ValueError(f"Animation id must be numeric, got: {anim_id!r}")
    return str(anim_id)


def _param_name(name: str) -> str:
    """Constrain DOM control names used in selectors (defence in depth)."""
    if not PARAM_NAME_RE.fullmatch(str(name)):
        raise ValueError(f"Invalid parameter name: {name!r}")
    return str(name)


def select_animation(page, anim_id: str):
    """Select an animation by numeric id; the id is passed, not interpolated."""
    anim_id = validate_animation_id(anim_id)
    clicked = page.evaluate(
        """(id) => {
            for (const img of document.querySelectorAll('.product-animation .product-image img')) {
                if (img.src.includes('/motions/' + id + '/')) {
                    img.closest('.product-animation').click();
                    return true;
                }
            }
            return false;
        }""",
        anim_id,
    )
    if not clicked:
        raise RuntimeError(f"Animation id={anim_id} not found on current page")


def set_checkbox(page, name: str, value: bool):
    """Set a checkbox control (mirror, inplace)."""
    name = _param_name(name)
    current = page.evaluate(
        """(name) => {
            const el = document.querySelector('input[name="' + name + '"]');
            return el ? el.checked : null;
        }""",
        name,
    )
    if current is None:
        raise RuntimeError(f"Checkbox '{name}' not found")
    if current != value:
        page.click(f'input[name="{name}"] + span, label:has(input[name="{name}"])')


def set_slider(page, name: str, value: int | str):
    """Set a slider value (Overdrive, arm-space, trim)."""
    name = _param_name(name)
    value = int(value)
    page.evaluate(
        """(name, value) => {
            const el = document.querySelector('input.animation-slider-value[name="' + name + '"]');
            if (!el) return;
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            setter.call(el, String(value));
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }""",
        name,
        value,
    )
