from bs4 import BeautifulSoup

from screens.safety import SafetyError, save_download

SCREEN_ID = "download"

_OPEN_BUTTON = ".sidebar-header button.btn-primary"
_CONFIRM_BUTTON = ".modal-footer button.btn-primary"
_CANCEL_BUTTON = ".modal-footer button.btn-default"

# Select indices inside the modal (all share same id, so positional)
_SELECT_FORMAT = 0
_SELECT_SKIN = 1
_SELECT_FPS = 2
_SELECT_KEYFRAME = 3

FORMAT_OPTIONS = {
    "fbx":        "fbx7_2019",
    "fbx_ascii":  "fbx7_2019_ascii",
    "fbx_unity":  "fbx7_unity",
    "fbx_7.4":    "fbx7_2014",
    "fbx_6.1":    "fbx6",
    "collada":    "dae_mixamo",
}


def matches(url: str, html: str) -> bool:
    return "mixamo.com" in url and "asset-download-modal" in html


def open_modal(page):
    if "asset-download-modal" not in page.content():
        page.click(_OPEN_BUTTON)
        page.wait_for_selector(_CANCEL_BUTTON, timeout=10_000)


def resolve_format(value: str) -> str:
    """Map a public format key (or internal value) to a Mixamo option value.

    Anything outside the fixed table is rejected, so caller input never
    reaches the page as an arbitrary string (F-02).
    """
    key = (value or "").strip().lower()
    if key in FORMAT_OPTIONS:
        return FORMAT_OPTIONS[key]
    if key in {item.lower() for item in FORMAT_OPTIONS.values()}:
        return key
    raise SafetyError(
        f"Unsupported format '{value}'. Choose from: {', '.join(FORMAT_OPTIONS)}"
    )


def set_option(page, index: int, value: str):
    # value is passed to the browser as an argument, never interpolated into JS
    page.evaluate(
        """(index, value) => {
            const sel = document.querySelectorAll('.asset-download-modal select')[index];
            if (!sel) return;
            const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
            setter.call(sel, value);
            sel.dispatchEvent(new Event('change', { bubbles: true }));
        }""",
        index,
        value,
    )


def set_format(page, value: str):
    set_option(page, _SELECT_FORMAT, resolve_format(value))


def set_skin(page, value: bool):
    set_option(page, _SELECT_SKIN, "true" if value else "false")


def set_fps(page, value: int):
    set_option(page, _SELECT_FPS, str(int(value)))


def confirm(page, output_path: str):
    with page.expect_download(timeout=60_000) as dl_info:
        page.click(_CONFIRM_BUTTON)
    return str(save_download(dl_info.value, output_path))


def get_settings(html: str, page=None) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    modal = soup.find(class_=lambda c: c and "asset-download-modal" in c.split())
    if not modal:
        return {}

    labels = [label.get_text(strip=True) for label in modal.find_all("label")]
    selects = modal.find_all("select")

    settings = {}
    for i, (label, select) in enumerate(zip(labels, selects)):
        key = label.lower().replace(" ", "_")
        if page is not None:
            try:
                value = page.evaluate(
                    f"() => {{ const els = document.querySelectorAll('.asset-download-modal select'); "
                    f"return els[{i}] ? els[{i}].value : ''; }}"
                )
            except Exception:
                value = _selected_value(select)
        else:
            value = _selected_value(select)

        opt = select.find("option", value=value)
        settings[key] = {"value": value, "label": opt.get_text(strip=True) if opt else value}

    return settings


def _selected_value(select) -> str:
    selected = select.find("option", selected=True)
    if selected:
        return selected.get("value", "")
    first = select.find("option")
    return first.get("value", "") if first else ""
