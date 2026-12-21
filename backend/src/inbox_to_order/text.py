"""Text normalisation shared by matching, checks and the rules extractor."""

import re
import unicodedata

NUMBER_WORDS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "oito": 8, "nove": 9, "dez": 10, "doze": 12, "quinze": 15, "vinte": 20,
    "trinta": 30, "meia duzia": 6, "uma duzia": 12, "duas duzias": 24,
}  # fmt: skip

UNIT_ALIASES = {
    "CX": ("cx", "cxs", "caixa", "caixas"),
    "FD": ("fd", "fds", "fardo", "fardos"),
    "KG": ("kg", "kgs", "quilo", "quilos", "kilo", "kilos"),
    "UN": (
        "un", "und", "unid", "uns", "unidade", "unidades", "pct", "pcts", "pacote", "pacotes",
        "saco", "sacos", "lata", "latas", "garrafa", "garrafas", "galao", "galoes", "pote",
        "potes", "frasco", "frascos", "balde", "baldes",
    ),
}  # fmt: skip
UNIT_BY_ALIAS = {alias: unit for unit, aliases in UNIT_ALIASES.items() for alias in aliases}


def fold(text: str) -> str:
    """Lowercase, without accents, single spaces."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def squash(text: str) -> str:
    """Only letters and digits, so line breaks and punctuation can't break a comparison."""
    return re.sub(r"[^a-z0-9]", "", fold(text))


def parse_number(text: str) -> float:
    """'1.200' -> 1200, '2,5' -> 2.5, '2.5' -> 2.5 (Brazilian notation first)."""
    if "," in text:
        return float(text.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        return float(text.replace(".", ""))
    return float(text)


def numbers_in(text: str) -> set[float]:
    folded = fold(text)
    found = {parse_number(n) for n in re.findall(r"\d+(?:[.,]\d+)*", folded)}
    found |= {
        float(value) for word, value in NUMBER_WORDS.items() if re.search(rf"\b{word}\b", folded)
    }
    return found


def normalise_unit(unit: str | None) -> str | None:
    """CX, FD, KG or UN; the original text if unknown, None if there was none."""
    if not unit or not unit.strip():
        return None
    key = fold(unit).strip(" .")
    return UNIT_BY_ALIAS.get(key, key.upper())
