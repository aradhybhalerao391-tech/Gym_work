"""ROYAL GYM backend application package.

Makes the in-repo `packages/database` and `backend/ml` packages importable
without requiring installation, since this is a non-packaged uv workspace.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
# Prepend repo packages so the real `rg_db` in packages/database wins over any
# stray top-level module (e.g. an old sqlite shim at the repo root).
for _p in (_ROOT / "backend" / "workers", _ROOT / "backend" / "ml", _ROOT / "packages" / "database"):
    _s = str(_p)
    if _s in sys.path:
        sys.path.remove(_s)
    sys.path.insert(0, _s)
