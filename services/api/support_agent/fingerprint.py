"""What a recorded run depends on. A trace recorded with other instructions, threshold, documents or graph is out of date: the evals say so."""

from __future__ import annotations

import hashlib
import json

from data.pipelines import rag as pipeline
from data.process import rag as knowledge

from pathlib import Path

from . import nodes
from .graph import GRAPH


def fingerprint() -> str:
    material = {
        "instructions": [pipeline.SYSTEM_PROMPT, pipeline.NO_CONTEXT, nodes.NO_INFORMATION, nodes.EMPTY_QUESTION, nodes.LIVE_DATA_ALREADY_ANSWERED],
        "min_score": pipeline.MIN_SCORE,
        "documents": {name: (knowledge.KNOWLEDGE_BASE / knowledge.file_name(name)).read_text(encoding="utf-8-sig").replace("\r\n", "\n") for name in knowledge.SOURCE_DOCUMENTS},
        "graph": sorted((edge.source, edge.target, edge.conditional) for edge in GRAPH.get_graph().edges),
        "rules": {name: (Path(__file__).parent / name).read_text(encoding="utf-8").replace("\r\n", "\n") for name in ("routing.py", "messages.py")},
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
