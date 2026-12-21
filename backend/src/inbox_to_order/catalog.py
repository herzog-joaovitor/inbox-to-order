"""Products and customers, and matching what a customer wrote against them."""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

from pydantic import BaseModel
from rapidfuzz import fuzz

from .text import fold, parse_number, squash

DATA = Path(__file__).parent / "data"
STOPWORDS = {"de", "da", "do", "das", "dos", "em", "e", "o", "a", "os", "as", "para", "pra", "tipo"}
ABBREVIATIONS = {
    "int": "integral", "desn": "desnatado", "cond": "condensado", "parbo": "parboilizado",
    "mussa": "mussarela", "muzzarela": "mussarela", "det": "detergente", "ref": "refinado",
    "refri": "refrigerante", "farinha": "farinha", "macarrao": "macarrao", "s/": "sem", "c/": "com",
}  # fmt: skip
SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|quilos?|g|gr|gramas?|ml|l|lt|litros?)\b")
TO_BASE = {"kg": ("g", 1000), "g": ("g", 1), "ml": ("ml", 1), "l": ("ml", 1000)}


class Product(BaseModel):
    sku: str
    name: str
    price_cents: int
    units: dict[str, int]
    default_unit: str


class Customer(BaseModel):
    code: str
    name: str
    contacts: list[str]


@dataclass(frozen=True)
class Match:
    product: Product
    score: float
    margin: float  # distance to the runner-up: small means the text fits two products


def _parse(text: str) -> tuple[list[str], set[tuple[str, float]]]:
    """Split a product description into words and sizes ('leite 1L' -> [leite], {(ml, 1000)})."""
    folded = fold(text)
    sizes = set()
    for number, unit in SIZE.findall(folded):
        key = {"q": "kg", "k": "kg", "g": "g", "m": "ml", "l": "l"}[unit[0]]
        kind, factor = TO_BASE[key]
        sizes.add((kind, parse_number(number) * factor))
    words = re.findall(r"[sc]/|[a-z0-9]+", SIZE.sub(" ", folded))
    return [ABBREVIATIONS.get(w, w) for w in words if w not in STOPWORDS], sizes


class Catalog:
    def __init__(self, products: list[Product], customers: list[Customer]):
        self.products = products
        self.customers = customers
        self.by_sku = {p.sku: p for p in products}
        self.customer_by_code = {c.code: c for c in customers}
        self._parsed = [(p, *_parse(p.name)) for p in products]

    @cached_property
    def _weights(self) -> dict[str, float]:
        """Rare words say more about a product than common ones (inverse document frequency)."""
        counts = Counter(w for _, words, _ in self._parsed for w in set(words))
        return {w: math.log(1 + len(self.products) / n) for w, n in counts.items()}

    def match(self, text: str) -> Match | None:
        """The closest product, or None if nothing resembles the text."""
        words, sizes = _parse(text)
        if not words:
            return None
        unknown = max(self._weights.values())
        ranked = sorted(
            ((self._score(words, sizes, w, s, unknown), p) for p, w, s in self._parsed),
            key=lambda pair: -pair[0],
        )
        (best, product), (second, _) = ranked[0], ranked[1]
        return Match(product, best, best - second) if best > 0 else None

    def _score(self, words, sizes, name_words, name_sizes, unknown) -> float:
        matched = total = 0.0
        hit = set()
        for word in words:
            closest = max(name_words, key=lambda n: fuzz.ratio(word, n))
            similarity = fuzz.ratio(word, closest) / 100
            if similarity >= 0.8:
                matched += similarity * self._weights[closest]
                total += self._weights[closest]
                hit.add(closest)
            else:
                total += self._weights.get(word, unknown)
        named = sum(self._weights[w] for w in set(name_words))
        coverage = matched / total
        completeness = sum(self._weights[w] for w in hit) / named
        score = 0.8 * coverage + 0.2 * completeness
        if sizes and name_sizes and not sizes & name_sizes:
            score *= 0.6  # right product, wrong pack
        return score

    def customer_by_sender(self, sender: str) -> Customer | None:
        key = squash(sender)
        return next((c for c in self.customers if key in map(squash, c.contacts)), None)

    def customer_by_name(self, name: str) -> Customer | None:
        scored = [(fuzz.token_set_ratio(fold(name), fold(c.name)), c) for c in self.customers]
        score, customer = max(scored, key=lambda pair: pair[0])
        return customer if score >= 85 else None


@lru_cache
def get_catalog() -> Catalog:
    def load(name):
        return json.loads((DATA / name).read_text(encoding="utf-8"))

    return Catalog(
        [Product(**p) for p in load("products.json")],
        [Customer(**c) for c in load("customers.json")],
    )
