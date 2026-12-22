"""AIExtractor with the network replaced."""

import json

import httpx2 as httpx
import pytest

from inbox_to_order.extract import AIExtractor, ExtractionFailed
from inbox_to_order.schemas import Message

ANSWER = json.dumps(
    {
        "is_new_order": True,
        "customer_name": None,
        "po_number": None,
        "delivery_text": None,
        "delivery_date": None,
        "lines": [{"source_text": "2 azeite", "product": "azeite", "quantity": 2, "unit": None}],
        "doubts": [],
    }
)
MESSAGE = Message(sender="a@b.example", received_at="2026-11-09T09:00:00-03:00", text="2 azeite")


def read(settings, content=ANSWER, status=200, requests=None):
    def handle(request):
        if requests is not None:
            requests.append(request)
        if status != 200:
            return httpx.Response(status, json={"errors": [{"message": "daily allocation used"}]})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 100, "neurons": 10.9},
            },
        )

    settings.cloudflare_account_id = "acc"
    client = httpx.Client(transport=httpx.MockTransport(handle))
    return AIExtractor(settings, client).extract(MESSAGE, "2 azeite")


def test_extracts_and_counts_use(settings):
    requests = []
    result = read(settings, requests=requests)
    assert result.extraction.lines[0].quantity == 2
    assert result.usage.neurons == 10.9
    assert "/accounts/acc/" in str(requests[0].url)
    sent = json.loads(requests[0].content)
    assert sent["messages"][1]["content"].startswith("Received: 2026-11-09 (segunda)")


def test_accepts_a_code_fence(settings):
    assert read(settings, f"```json\n{ANSWER}\n```").extraction.is_new_order


@pytest.mark.parametrize("content", [None, "", "Sorry", ANSWER[:-20], "{}"])
def test_unusable_answers_fail_but_are_counted(settings, content):
    with pytest.raises(ExtractionFailed) as failure:
        read(settings, content)
    assert failure.value.usage.neurons == 10.9


@pytest.mark.parametrize("status", [401, 429, 500])
def test_refused_calls_fail(settings, status):
    with pytest.raises(ExtractionFailed, match=str(status)):
        read(settings, status=status)
