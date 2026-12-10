"""RFP intake over HTTP: upload a PDF and follow its ticket.

This package only handles HTTP. The graph, the tables and the logic live in ``data/pipelines/rfp_intake/``.
"""

import sys
from pathlib import Path

# ``data`` lives at the root of the repository, outside ``services/api`` (same arrangement as ``reporting/__init__.py``).
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)
