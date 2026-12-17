"""Inventory tool: the stock the inventory manager has NOW for the products a question names. Read only.

It calls ``list_assets`` of the inventory service (what ``GET /inventory/products`` uses), without its cache.
"""

from __future__ import annotations

import logging
import unicodedata

from .contracts import InventoryQuery, InventoryResult, Product
from .tickets import _as_data
from .timeout import ToolTimeout, within

logger = logging.getLogger(__name__)
INVENTORY_TIMEOUT_SECONDS = 5.0  # a remote database may take a moment to open its first connection


def words(text: str) -> set[str]:
    """The words of ``text`` without accents, case or plural ending, to compare "portátiles" with "Portátil"."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    found = set()
    for word in "".join(c if c.isalnum() else " " for c in plain).split():
        if len(word) > 4 and word.endswith("es") and word[-3] not in "aeiou":
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s"):
            word = word[:-1]
        found.add(word)
    return found


def _read(query: InventoryQuery) -> InventoryResult:
    from sqlmodel import Session

    from inventory import service
    from inventory.database import get_engine

    with Session(get_engine()) as session:
        assets = service.list_assets(session, office=query.office)
    wanted = words(" ".join(query.terms))
    if wanted:  # the products whose name shares the MOST words with the question
        scored = [(len(words(f"{asset.name} {asset.sku}") & wanted), asset) for asset in assets]
        best = max((score for score, _ in scored), default=0)
        assets = [asset for score, asset in scored if score == best and score > 0]
    products = [Product(name=a.name, sku=a.sku, office=a.office.value, current_stock=a.current_stock, minimum_stock=a.minimum_stock) for a in assets]
    return InventoryResult(outcome="found" if products else "not_found", products=products[:10])


def _cleaned(result: InventoryResult) -> InventoryResult:
    """Name and SKU are written by people and end up in the answer: they are data, as the free text of a ticket is."""
    products = [product.model_copy(update={"name": _as_data(product.name), "sku": _as_data(product.sku)}) for product in result.products]
    return result.model_copy(update={"products": products})


def lookup_stock(query: InventoryQuery, timeout: float = INVENTORY_TIMEOUT_SECONDS) -> InventoryResult:
    """Never raises: a failure or a timeout is an outcome, so the graph can take its fallback."""
    try:
        return _cleaned(within(timeout, lambda: _read(query)))
    except ToolTimeout:
        logger.error("Inventory tool: the inventory manager did not answer in %s s", timeout)
        return InventoryResult(outcome="timeout")
    except Exception as problem:  # noqa: BLE001
        logger.error("Inventory tool failed: %s", type(problem).__name__)
        return InventoryResult(outcome="unavailable")
