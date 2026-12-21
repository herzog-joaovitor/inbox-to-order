"""Writes orders.jsonl: 100 orders from templates plus the handwritten ones.

Run: uv run python evals/build_dataset.py   (same seed, same file)
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

from handwritten import CASES

from inbox_to_order.catalog import get_catalog

SEED = 20261221
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# How customers write each product. The first two are used in development orders and the last two in
# test orders, so thresholds are never judged on wording they were tuned on.
WRITTEN = {
    "LAT-001": ["leite integral 1L", "leite integral", "leite int 1 litro", "Leite UHT integral"],
    "LAT-002": ["leite desnatado 1L", "leite desn", "leite desnatado", "leite desnatdo 1l"],
    "LAT-003": ["leite condensado 395g", "leite cond", "leite condensado", "leite condençado"],
    "LAT-004": ["creme de leite 200g", "creme leite 200 g", "creme de leite 200gr",
                "creme de leite caixinha 200g"],
    "LAT-005": ["creme de leite 1L", "creme de leite 1 litro", "creme leite 1L",
                "creme de leite 1lt"],
    "LAT-006": ["manteiga com sal 500g", "manteiga c/ sal", "manteiga com sal", "mantega com sal"],
    "LAT-007": ["manteiga sem sal 500g", "manteiga s/ sal", "manteiga sem sal", "mantega sem sal"],
    "LAT-008": ["queijo mussarela", "mussarela", "muzzarela", "queijo mussarela em peça"],
    "LAT-009": ["queijo prato", "queijo prato peça", "prato (queijo)", "queijo prato inteiro"],
    "FRI-001": ["presunto cozido", "presunto", "presunto cozido peça", "prezunto"],
    "FRI-002": ["bacon em manta", "bacon", "bacon manta", "beicon"],
    "FRI-003": ["linguiça calabresa", "calabresa", "linguica calabreza", "ling. calabresa"],
    "GRA-001": ["arroz branco 5kg", "arroz branco", "arroz branco 5 kg", "arroz branco tipo 1 5kg"],
    "GRA-002": ["arroz parboilizado 5kg", "arroz parbo", "arroz parboilizado",
                "arroz parborizado 5kg"],
    "GRA-003": ["feijão preto 1kg", "feijao preto", "feijão preto", "feijao preto 1 kg"],
    "GRA-004": ["feijão carioca 1kg", "feijao carioca", "feijão carioca", "feijão carioquinha 1kg"],
    "GRA-005": ["farinha de trigo 1kg", "farinha trigo 1 kg", "farinha 1kg", "far. de trigo 1kg"],
    "GRA-006": ["farinha de trigo 25kg", "farinha trigo 25 kg", "farinha 25kg",
                "far. de trigo 25kg"],
    "GRA-007": ["açúcar refinado 1kg", "açucar refinado", "acucar ref 1kg", "açúcar refinado"],
    "GRA-008": ["açúcar cristal 5kg", "açucar cristal", "acucar cristal 5kg", "assucar cristal"],
    "GRA-009": ["sal refinado 1kg", "sal 1kg", "sal", "sal refinado"],
    "GRA-010": ["macarrão espaguete 500g", "espaguete", "macarrao espaguete", "espagueti 500g"],
    "GRA-011": ["macarrão penne 500g", "penne", "macarrao penne", "pene 500g"],
    "OLE-001": ["óleo de soja 900ml", "oleo de soja", "óleo soja", "oleo 900ml"],
    "OLE-002": ["azeite extravirgem 500ml", "azeite", "azeite extra virgem", "azeite 500ml"],
    "MOL-001": ["molho de tomate 340g", "molho de tomate", "molho tomate", "molho tomate sachê"],
    "MOL-002": ["extrato de tomate 2kg", "extrato de tomate", "extrato tomate",
                "estrato de tomate 2kg"],
    "MOL-003": ["maionese 3kg", "maionese", "maionese 3 kg", "maionese balde 3kg"],
    "MOL-004": ["ketchup 3kg", "ketchup", "catchup 3kg", "ketchup balde"],
    "BEB-001": ["café torrado e moído 500g", "cafe 500g", "café moído", "café em pó 500g"],
    "BEB-002": ["água mineral sem gás 500ml", "agua sem gas", "água s/ gás", "agua mineral s gas"],
    "BEB-003": ["água mineral com gás 500ml", "agua com gas", "água c/ gás", "agua mineral c gas"],
    "LIM-001": ["detergente neutro 500ml", "detergente 500ml", "det neutro 500ml",
                "detergente 500 ml"],
    "LIM-002": ["detergente neutro 5L", "detergente 5L", "det neutro 5 litros", "detergente 5 lt"],
    "LIM-003": ["água sanitária 5L", "agua sanitaria", "água sanitária", "agua sanitária 5 litros"],
    "LIM-004": ["papel toalha interfolhado", "papel toalha", "papel toalha interfolha",
                "toalha interfolhada"],
    "LIM-005": ["guardanapo 22x20cm", "guardanapo", "guardanapos", "guardanapo de papel"],
    "LIM-006": ["saco de lixo 100L", "saco de lixo", "sacos de lixo 100 litros", "saco lixo 100L"],
}  # fmt: skip
UNIT_WORDS = {
    "CX": (["cx"], ["caixa", "caixas"]),
    "FD": (["fd"], ["fardo", "fardos"]),
    "KG": (["kg"], ["kg", "kg"]),
    "UN": (["un"], ["unidade", "unidades"]),
}


def quantity_text(rng, quantity, unit, default, casual):
    short, (one, many) = UNIT_WORDS[unit]
    if unit == default and unit != "KG" and casual and rng.random() < 0.4:
        return str(quantity)
    return f"{quantity} {rng.choice(short) if casual else (one if quantity == 1 else many)}"


def generate(rng, index, split, catalog):
    customer = catalog.customers[index % len(catalog.customers)]
    received = date(2026, 11, 2) + timedelta(days=rng.randrange(26))
    style = ["list", "sentence", "email", "table", "pdf"][index % 5]
    variants = slice(0, 2) if split == "dev" else slice(2, 4)
    lines, items = [], []
    for product in rng.sample(catalog.products, rng.randint(2, 7)):
        unit = rng.choice(list(product.units))
        quantity = rng.randint(1, 12)
        written = rng.choice(WRITTEN[product.sku][variants])
        lines.append({"sku": product.sku, "quantity": quantity, "unit": unit})
        amount = quantity_text(rng, quantity, unit, product.default_unit, style != "email")
        items.append((amount, written, quantity, unit))

    delivery = delivery_text = None
    if rng.random() < 0.6:
        ahead = rng.randint(1, 6)
        delivery = received + timedelta(days=ahead)
        choices = [f"{delivery:%d/%m}", WEEKDAYS[delivery.weekday()]]
        delivery_text = rng.choice(choices + (["amanhã"] * 2 if ahead == 1 else []))
    po = f"{rng.randint(1000, 99999)}" if style in ("email", "table", "pdf") else None

    if style == "list":
        body = [rng.choice(["bom dia", "Oi, tudo bem?", "boa tarde, segue pedido", "opa"])]
        body += [f"{a} {w}" for a, w, *_ in items]
        if delivery_text:
            body.append(
                rng.choice(["entregar {}", "pra {} pfv", "consegue {}?"]).format(delivery_text)
            )
    elif style == "sentence":
        listed = [f"{a} de {w}" if " " in a else f"{a} {w}" for a, w, *_ in items]
        text = f"{', '.join(listed[:-1])} e {listed[-1]}"
        start = rng.choice(["Oi! Preciso de ", "bom dia, me manda ", "Boa tarde, separa pra mim "])
        body = [
            start
            + text
            + (f", pra {delivery_text}" if delivery_text else "")
            + rng.choice([", obrigado", " 🙏", ". Valeu!"])
        ]
    elif style == "email":
        body = [f"Prezados,\n\nSegue nosso pedido nº {po}:\n"]
        body += [f"- {a} de {w}" for a, w, *_ in items]
        if delivery_text:
            body.append(f"\nEntrega: {delivery_text}.")
        body.append(f"\nAtenciosamente,\n{customer.name}")
    else:
        body = [f"PEDIDO DE COMPRA {po}", customer.name, "", "Produto | Qtd | Un"]
        body += [f"{w} | {q} | {u}" for _, w, q, u in items]
        if delivery_text:
            body.append(f"\nData de entrega: {delivery_text}")
    return {
        "id": f"{style}-{index:03}", "split": split, "kind": style, "sender": customer.contacts[0],
        "received_at": f"{received}T09:00:00-03:00", "text": "\n".join(body),
        "as_pdf": style == "pdf",
        "expected": {
            "customer_code": customer.code, "po_number": po,
            "delivery_date": str(delivery) if delivery else None, "lines": lines,
            "must_review": False,
        },
    }  # fmt: skip


def main():
    rng = random.Random(SEED)
    catalog = get_catalog()
    # Styles repeat every 5 orders, so alternate blocks of 5 between the splits.
    cases = [generate(rng, i, "dev" if i // 5 % 2 == 0 else "test", catalog) for i in range(100)]
    for i, (sender, day, text, expected) in enumerate(CASES):
        cases.append(
            {
                "id": f"hand-{i:03}",
                "split": "dev" if i % 2 == 0 else "test",
                "kind": "handwritten",
                "sender": sender,
                "received_at": f"{day}T09:00:00-03:00",
                "text": text,
                "as_pdf": False,
                "expected": expected,
            }  # fmt: skip
        )
    path = Path(__file__).parent / "orders.jsonl"
    path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), "utf-8")
    print(f"{len(cases)} orders written to {path}")


if __name__ == "__main__":
    main()
