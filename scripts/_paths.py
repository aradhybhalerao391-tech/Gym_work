"""Make the in-repo Python packages importable when running scripts from the repo root."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "backend" / "api", ROOT / "backend" / "ml", ROOT / "backend" / "workers", ROOT / "packages" / "database"):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)
