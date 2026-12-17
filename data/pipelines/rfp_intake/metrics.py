"""Size and readability figures of an RFP, to anticipate how costly it will be to process.

The scores come from py-readability-metrics. Their limits are reported next to the figures instead of hidden:
- they need at least 100 words;
- the formulas were designed for English, so for Spanish or mixed documents they are only a rough guide;
- the library needs the nltk "punkt_tab" data at run time.
The word count and the token estimate do not depend on any of that and are always present.
"""

import re

from readability import Readability
from readability.exceptions import ReadabilityException

from data.pipelines.rfp_intake.convert import TABLES_HEADING

SCORES = ("flesch", "flesch_kincaid", "gunning_fog")
MINIMUM_WORDS = 100
LANGUAGE_NOTE = "Fórmulas pensadas para inglés: orientativas en documentos en español o con idiomas mezclados."


def readability_metrics(text: str) -> dict:
    """Return word_count, estimated_tokens, the three scores (or None) and a note saying how to read them."""
    # The agents read the whole Markdown, so the cost estimate counts it all. The appended tables repeat words of the body,
    # so for the size and the scores of the document they are left out.
    sent = text.strip()
    text = sent.split(TABLES_HEADING)[0].strip()
    words = len(re.findall(r"\w+", text))
    result = {
        "word_count": words,
        # Rule of thumb of about four characters per token: an estimate, not the count of any particular model.
        "estimated_tokens": (len(sent) + 3) // 4,
        **{name: None for name in SCORES},
        "note": LANGUAGE_NOTE,
    }
    try:
        analysis = Readability(text)
        for name in SCORES:
            result[name] = round(getattr(analysis, name)().score, 2)
    except ReadabilityException:
        result["note"] = f"Sin puntuaciones: las fórmulas necesitan al menos {MINIMUM_WORDS} palabras."
    except LookupError:
        result["note"] = "Sin puntuaciones: faltan los datos 'punkt_tab' de nltk."
    return result
