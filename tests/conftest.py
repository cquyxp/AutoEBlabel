"""
测试固定配置。
确保临时目录和缓存目录可复现。
"""

import os
import tempfile
from pathlib import Path

_ORIGINAL_MKDIR = os.mkdir


def _safe_mkdir(path, mode=0o777, *, dir_fd=None):
    """Avoid Windows ACL issues caused by explicit directory modes."""
    if dir_fd is not None:
        return _ORIGINAL_MKDIR(path, mode, dir_fd=dir_fd)
    return _ORIGINAL_MKDIR(path)


os.mkdir = _safe_mkdir

TMP_ROOT = Path(__file__).resolve().parents[1] / ".test-run"
TMP_ROOT.mkdir(exist_ok=True)

# Windows 环境下系统临时目录可能没有写权限；强制固定到仓库内。
for key in ("TMP", "TEMP", "TMPDIR", "PYTEST_TMPDIR"):
    os.environ[key] = str(TMP_ROOT)

tempfile.tempdir = str(TMP_ROOT)


def _safe_mkdtemp(suffix=None, prefix=None, dir=None):
    """Create temp dirs with traversable permissions on Windows."""
    suffix = "" if suffix is None else suffix
    prefix = "tmp" if prefix is None else prefix
    base = Path(tempfile.gettempdir() if dir is None else dir)
    base.mkdir(parents=True, exist_ok=True)

    for name in tempfile._get_candidate_names():
        path = base / f"{prefix}{name}{suffix}"
        try:
            path.mkdir()
            return str(path)
        except FileExistsError:
            continue

    raise FileExistsError("No usable temporary directory name found")


tempfile.mkdtemp = _safe_mkdtemp
