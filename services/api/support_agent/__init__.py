"""Support agent of Nexova: the knowledge base (RAG) as an explicit, traceable LangGraph graph.

No search and no generation is written here: the nodes call ``retrieve()`` and ``generate_answer()`` of ``data/pipelines/rag.py``.

This package does not import ``core``: loading the settings of the API would read ``services/api/.env`` just by importing the graph.
"""

import sys
from pathlib import Path

# ``data`` lives at the root of the repository, outside services/api (same reason and same way as reporting/__init__.py): at the END of the path.
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)
