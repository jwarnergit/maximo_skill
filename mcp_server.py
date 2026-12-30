#!/usr/bin/env python3
"""
MCP server for mixamo-operator.
Exposes Mixamo automation as tools for Claude Code.

Usage — add to Claude Code MCP settings:
  {
    "mcpServers": {
      "mixamo": {
        "command": "python",
        "args": ["C:\\\\Users\\\\vital\\\\Projects\\\\mixamo-operator\\\\mcp_server.py"]
      }
    }
  }

NOTE: Do not run main.py at the same time — both use the same browser profile.
"""
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from playwright.async_api import async_playwright, BrowserContext, Page

from screens.auth import is_logged_in
from screens.animations import (
    get_character_name,
    is_t_pose,
    get_selected_animation,
    get_animation_list,
)
from screens.controls import select_animation as select_animation_ui, set_checkbox, set_slider
from screens.download import (
    get_settings as get_download_settings,
    resolve_format,
    save_download,
    set_option,
)
from screens.safety import SafetyError, validate_upload_path
from screens.upload import get_status as get_upload_status

MIXAMO_URL = "https://www.mixamo.com"
PROFILE_DIR = Path(__file__).parent / "browser_profile"

mcp = FastMCP("mixamo-mcp")

_pw = None
_context: BrowserContext | None = None
_page: Page | None = None


async def _get_page() -> Page:
    global _pw, _context, _page
    if _page is not None:
        try:
            await _page.evaluate("1")
            return _page
        except Exception:
            _page = None

    PROFILE_DIR.mkdir(exist_ok=True)
    _pw = await async_playwright().start()
    _context = await _pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        headless=True,
        viewport={"width": 1280, "height": 900},
    )
    pages = _context.pages
    _page = pages[0] if pages else await _context.new_page()
    await _page.goto(MIXAMO_URL)
    await _page.wait_for_load_state("networkidle")
    return _page


async def _html_url(page: Page) -> tuple[str, str]:
    url = await page.evaluate("window.location.href")
    html = await page.content()
    return html, url


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def status() -> str:
    """Get current Mixamo screen state: character, selected animation, and all params."""
    page = await _get_page()
    html, url = await _html_url(page)
    logged = is_logged_in(url, html)
    lines = [f"url: {url}", f"logged_in: {logged}"]

    if "autorig-modal" in html:
        st = get_upload_status(html)
        lines.append(f"screen: upload")
        lines.append(f"state: {st.get('state')}")
        if st.get("text"):
            lines.append(f"message: {st['text']}")
        if st.get("progress") is not None:
            lines.append(f"progress: {st['progress']}%")

    elif "asset-download-modal" in html:
        settings = get_download_settings(html)
        lines.append("screen: download")
        for k, v in settings.items():
            lines.append(f"  {k}: {v['label']} ({v['value']})")

    elif logged:
        char = get_character_name(html)
        lines.append("screen: animations")
        lines.append(f"character: {char}")
        if is_t_pose(html):
            lines.append("animation: none (T-pose)")
        else:
            anim = get_selected_animation(html)  # HTML-only, no sync page
            if anim:
                for cb in ("mirror", "inplace"):
                    try:
                        val = await page.evaluate(
                            f"() => {{ const el = document.querySelector('input[name=\"{cb}\"]');"
                            f" return el ? el.checked : false; }}"
                        )
                        anim["params"][cb] = val
                    except Exception:
                        pass
                lines.append(f"animation: {anim['name']} (id={anim['id']})")
                lines.append(f"description: {anim['description']}")
                lines.append(f"params: {anim['params']}")
    else:
        lines.append("screen: login/landing (not authenticated)")

    return "\n".join(lines)


@mcp.tool()
async def list_animations(query: str = "") -> str:
    """
    List animations. Optionally filter by query string.
    Returns current page of results with IDs and names.
    """
    page = await _get_page()
    url = "https://www.mixamo.com/#/?page=1&type=Motion%2CMotionPack"
    if query:
        url += f"&query={query}"
    await page.goto(url, wait_until="domcontentloaded")
    await page.wait_for_load_state("networkidle")
    await page.wait_for_selector(".product-animation", timeout=15_000)
    html = await page.content()
    result = get_animation_list(html)
    p = result["pagination"]
    lines = [f"Page {p['page']} of {p['total_pages']} ({p['total']} total)"]
    for a in result["items"]:
        marker = "*" if a["selected"] else " "
        lines.append(f"[{marker}] {a['id']}  {a['name']}")
    return "\n".join(lines)


@mcp.tool()
async def select_animation(animation_id: str) -> str:
    """Select an animation by its numeric ID (must be visible on the current page)."""
    page = await _get_page()
    try:
        select_animation_ui(page, animation_id)
    except (ValueError, RuntimeError) as exc:
        return f"Animation id={animation_id} not selected: {exc}"
    await page.wait_for_load_state("networkidle")
    return f"Selected animation id={animation_id}"


@mcp.tool()
async def set_param(name: str, value: str) -> str:
    """
    Set an animation parameter.
    Checkbox params (value: true/false): inplace, mirror
    Slider params (value: 0-100): overdrive, arm-space, trim
    """
    CHECKBOX_PARAMS = {"inplace", "mirror"}
    SLIDER_PARAMS = {"overdrive", "arm-space", "trim"}
    page = await _get_page()

    if name in CHECKBOX_PARAMS:
        bool_val = value.lower() in ("true", "1", "yes", "on")
        try:
            set_checkbox(page, name, bool_val)
        except RuntimeError as exc:
            return f"Checkbox '{name}' not available — is an animation selected? ({exc})"
        return f"{name} = {bool_val}"

    if name in SLIDER_PARAMS:
        try:
            int_val = int(value)
        except ValueError:
            return f"Expected integer for '{name}', got '{value}'"
        try:
            set_slider(page, name, int_val)
        except ValueError as exc:
            return str(exc)
        return f"{name} = {int_val}"

    return f"Unknown param '{name}'. Checkboxes: inplace, mirror. Sliders: overdrive, arm-space, trim"


@mcp.tool()
async def upload_character(file_path: str) -> str:
    """Upload a character file (.fbx or .obj) to the Mixamo Auto-Rigger."""
    try:
        src = validate_upload_path(file_path)
    except SafetyError as exc:
        return f"Upload rejected: {exc}"

    page = await _get_page()
    html = await page.content()
    if "autorig-modal" not in html:
        await page.click('button:has-text("Upload Character")')
        await page.wait_for_selector('a:has-text("Select character file")', timeout=10_000)

    async with page.expect_file_chooser() as fc_info:
        await page.click('a:has-text("Select character file")')
    fc = await fc_info.value
    await fc.set_files(str(src))
    return f"Upload started: {src.name} — call status() to track progress"


@mcp.tool()
async def download_animation(
    output_path: str,
    format: str = "fbx_unity",
    skin: bool = False,
    fps: int = 30,
) -> str:
    """
    Download the currently selected animation.
    format: fbx | fbx_ascii | fbx_unity | fbx_7.4 | fbx_6.1 | collada
    skin: include skin mesh
    fps: frames per second
    Output is confined to the project root and capped at 10 MB (F-04).
    """
    try:
        fmt = resolve_format(format)
    except SafetyError as exc:
        return f"Download rejected: {exc}"

    page = await _get_page()
    html = await page.content()
    if "asset-download-modal" not in html:
        await page.click(".sidebar-header button.btn-primary")
        await page.wait_for_selector(".modal-footer button.btn-default", timeout=10_000)

    set_option(page, 0, fmt)
    set_option(page, 1, "true" if skin else "false")
    set_option(page, 2, str(fps))

    async with page.expect_download(timeout=60_000) as dl_info:
        await page.click(".modal-footer button.btn-primary")
    try:
        saved = save_download(dl_info.value, output_path)
    except SafetyError as exc:
        return f"Download rejected: {exc}"
    return f"Saved: {saved}"


@mcp.tool()
async def confirm_review() -> str:
    """Click Next on the Auto-Rigger review screen to confirm the character rig."""
    page = await _get_page()
    await page.click(".modal-footer button.btn-primary")
    return "Confirmed."


@mcp.tool()
async def close_upload_modal() -> str:
    """Close/dismiss the upload modal without completing."""
    page = await _get_page()
    await page.click(".autorig-modal .modal-header button.close")
    return "Upload modal closed."


if __name__ == "__main__":
    mcp.run()
