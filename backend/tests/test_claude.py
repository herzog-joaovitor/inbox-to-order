"""ClaudeExtractor against the real SDK, with the network replaced."""

import json

import anthropic
import httpx2 as httpx
import pytest

from inbox_to_order.extract import PRICES, ClaudeExtractor, ExtractionFailed
from inbox_to_order.pdf import render
from inbox_to_order.schemas import Message

ANSWER = {
    "is_new_order": True,
    "customer_name": None,
    "po_number": None,
    "delivery_text": None,
    "delivery_date": None,
    "lines": [{"source_text": "2 azeite", "product": "azeite", "quantity": 2, "unit": None}],
    "doubts": [],
}


def extractor(settings, stop_reason="end_turn", text=None, model="claude-opus-5-6"):
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": [{"type": "text", "text": text or json.dumps(ANSWER)}],
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 200},
            },
        )

    client = anthropic.Anthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx.MockTransport(handle)),
    )
    return ClaudeExtractor(settings, client), requests


def message(**kwargs):
    return Message(sender="a@b.example", received_at="2026-11-09T09:00:00-03:00", **kwargs)


def test_extracts_and_counts_cost(settings):
    claude, requests = extractor(settings)
    result = claude.extract(message(text="2 azeite"), "2 azeite")
    assert result.extraction.lines[0].quantity == 2
    assert result.usage.cost_usd == pytest.approx((1000 * 4 + 200 * 20) / 1e6)
    sent = requests[0]
    assert sent["output_config"]["effort"] == "low"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert "2026-11-09 (segunda)" in sent["messages"][0]["content"][0]["text"]


def test_sends_the_pdf_itself(settings):
    claude, requests = extractor(settings)
    claude.extract(message(pdf=render("2 azeite")), "2 azeite")
    assert requests[0]["messages"][0]["content"][0]["source"]["media_type"] == "application/pdf"


@pytest.mark.parametrize(
    ("stop_reason", "text"),
    [("refusal", None), ("schema_enforcement_failed", None), ("max_tokens", '{"is_new')],
)
def test_unusable_answers_fail(settings, stop_reason, text):
    claude, _ = extractor(settings, stop_reason, text)
    with pytest.raises(ExtractionFailed):
        claude.extract(message(text="2 azeite"), "2 azeite")


def test_unknown_model_costs_the_highest_price(settings):
    claude, _ = extractor(settings, model="something-new")
    cost = claude.extract(message(text="2 azeite"), "2 azeite").usage.cost_usd
    assert cost == pytest.approx((1000 * max(PRICES.values())[0] + 200 * 25) / 1e6)
