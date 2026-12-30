"""Filesystem guards for Mixamo uploads and downloads (findings F-03 / F-04).

Policy implemented here:
  * Downloads are confined to a project root (default C:\\dev\\Unity\\Workspace)
    and capped at 10 MB, so a tool call cannot write to an arbitrary path or
    fill the disk.
  * Uploads are restricted to .fbx / .obj (archives rejected) and size-capped.

Every path is resolved (collapsing ".." and symlinks) before the containment
check, so neither traversal nor symlink escape is possible. The guards are
pure stdlib so they can be unit-tested without Playwright or the MCP SDK.

Override the root with the MIXAMO_ROOT environment variable.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Directory downloads are confined to. Override with MIXAMO_ROOT.
ROOT = Path(os.environ.get("MIXAMO_ROOT", r"C:\dev\Unity\Workspace")).expanduser()

#: Mixamo exports are typically 3-400 KB; 10 MB leaves generous headroom.
MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024

#: Source characters can be considerably larger than an export.
MAX_UPLOAD_BYTES = 100 * 1024 * 1024

#: F-03: archives are no longer accepted (they can carry unintended files).
UPLOAD_SUFFIXES = frozenset({".fbx", ".obj"})


class SafetyError(ValueError):
    """A transfer would break the confinement or size policy."""


def _key(path: Path) -> str:
    return os.path.normcase(str(path))


def _root() -> Path:
    root = ROOT.resolve()
    if not root.is_dir():
        raise SafetyError(f"Project root does not exist: {root}")
    return root


def _contained(candidate: Path, root: Path) -> Path:
    resolved = candidate.resolve()
    try:
        inside = os.path.commonpath([_key(root), _key(resolved)]) == _key(root)
    except ValueError:  # different drives on Windows
        inside = False
    if not inside:
        raise SafetyError(f"Path is outside the allowed root ({root}): {resolved}")
    return resolved


def validate_download_path(
    output_path: str | Path,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    overwrite: bool = True,
) -> Path:
    """Return a safe download destination, or raise SafetyError."""
    root = _root()
    candidate = Path(output_path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    target = _contained(candidate, root)
    if target.exists() and not overwrite:
        raise SafetyError(f"Refusing to overwrite existing file: {target}")
    return target


def validate_upload_path(file_path: str | Path, max_bytes: int = MAX_UPLOAD_BYTES) -> Path:
    """Return a safe source path for an upload, or raise SafetyError."""
    src = Path(file_path).expanduser()
    if not src.is_file():
        raise SafetyError(f"Not a file: {src}")
    if src.suffix.lower() not in UPLOAD_SUFFIXES:
        raise SafetyError(
            f"Unsupported format '{src.suffix or '(none)'}' - use .fbx or .obj"
        )
    size = src.stat().st_size
    if size > max_bytes:
        raise SafetyError(f"File is {size} bytes, over the {max_bytes} byte limit")
    return src


def save_download(
    download,
    output_path: str | Path,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    overwrite: bool = True,
) -> Path:
    """Save a Playwright download to a guarded destination.

    Writes to a temporary file in the destination directory first, checks the
    size, then renames it into place. A rejected download leaves nothing
    behind - no partial or oversized file in the project.
    """
    target = validate_download_path(output_path, max_bytes, overwrite)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.part"
    try:
        download.save_as(str(tmp))
        size = tmp.stat().st_size
        if size > max_bytes:
            raise SafetyError(
                f"Download is {size} bytes, over the {max_bytes} byte limit; "
                "nothing was saved"
            )
        os.replace(tmp, target)
        return target
    finally:
        if tmp.exists():
            tmp.unlink()
