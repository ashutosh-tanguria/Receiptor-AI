import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from google.genai import types
from sqlalchemy import select

from receiptor import pipeline, providers
from receiptor.config import Settings
from receiptor.db import Database, Usage, Workspace, new_token
from receiptor.documents import Page
from receiptor.providers import ProviderError, ProviderPool, Route, failure, gemini_output_schema
from receiptor.schema import Claim, Extraction, Verification


def test_gemini_schema_retains_structure_without_excess_decoder_constraints():
    output = gemini_output_schema(Extraction.model_json_schema())
    assert output["additionalProperties"] is False
    assert output["properties"]["total"]["anyOf"][0]["$ref"] == "#/$defs/Claim"
    assert "maxItems" not in output["properties"]["line_items"]
    assert "maxLength" not in output["$defs"]["Claim"]["properties"]["quote"]
    assert not failure(429, {}).retry


def test_gemini_transport_preserves_safety_block_reason(tmp_path, monkeypatch):
    response = types.GenerateContentResponse(
        prompt_feedback=types.GenerateContentResponsePromptFeedback(
            block_reason=types.BlockedReason.BLOCKED_REASON_UNSPECIFIED,
        ),
        candidates=[types.Candidate(finish_reason=types.FinishReason.SAFETY)],
    )
    models = SimpleNamespace(generate_content=lambda **_: response)
    monkeypatch.setattr(providers.genai, "Client", lambda **_: nullcontext(SimpleNamespace(models=models)))
    with pytest.raises(ProviderError, match="provider_safety_blocked"):
        ProviderPool.request(Route("gemini", "synthetic", "mock", True), Extraction, "Test", [])

    settings, db, workspace = workspace_db(
        tmp_path,
        gemini_api_key="mock",
        gemini_model="fixture-gemini",
        groq_api_key="mock",
        groq_text_model="fixture-groq",
    )
    pool = ProviderPool(settings, db)
    monkeypatch.setattr(pool, "capability_issue", lambda *_: None)
    assert pool.generate(workspace, None, Extraction, "Test", [], [], "extract") == (
        None,
        "provider_safety_blocked",
    )
    with db.session() as session:
        assert [(record.provider, record.status) for record in session.scalars(select(Usage))] == [
            ("gemini", "provider_safety_blocked"),
        ]


def workspace_db(tmp_path, **values):
    config = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'providers.sqlite'}",
        ai_free_tier_confirmed=True,
        **values,
    )
    db = Database(config)
    db.migrate()
    with db.session(write=True) as session:
        owner = Workspace(token_hash=new_token()[1], name="Test", currency="INR")
        session.add(owner)
        session.flush()
    return config, db, owner.id


def test_mock_rate_limit_and_timeout_fall_back_with_real_usage_accounting(tmp_path, monkeypatch):
    configuration, db, workspace = workspace_db(
        tmp_path,
        gemini_api_key="mock",
        gemini_model="fixture-gemini",
        groq_api_key="mock",
        groq_vision_model="fixture-groq",
    )
    pool = ProviderPool(configuration, db)
    calls = []
    metadata = {
        "gemini": {
            "fixture-gemini": {
                "supportedGenerationMethods": ["generateContent"],
                "inputTokenLimit": 16384,
                "outputTokenLimit": 8192,
            }
        },
        "groq": {"fixture-groq": {"id": "fixture-groq", "context_window": 131072}},
    }
    monkeypatch.setattr(pool, "discover", lambda route: (metadata[route.provider], None))

    def fake_request(route, schema, prompt, pages):
        calls.append(route.provider)
        if route.provider == "gemini":
            if len(calls) == 1:
                raise failure(429, {"retry-after": "0"})
            raise httpx.ReadTimeout("synthetic provider timeout")
        return json.dumps({"document_kind": "receipt"}), {"input_tokens": 63, "output_tokens": 14}

    monkeypatch.setattr(pool, "request", fake_request)
    result, reason = pool.generate(
        workspace, None, Extraction, "test", [Page(1, b"mock", 2, 2, "")], [], "extract"
    )
    assert result.document_kind == "receipt"
    assert reason is None
    assert calls == ["gemini", "gemini", "groq"]
    with db.session() as session:
        records = list(session.scalars(select(Usage).order_by(Usage.created)))
        assert [record.status for record in records] == ["rate_limited", "provider_timeout_or_network", "ok"]
        assert records[-1].data["input_tokens"] == 63
        assert records[-1].data["fallback_reason"] == "provider_timeout_or_network"


def test_zero_paid_or_unconfirmed_route_and_atomic_global_budget(tmp_path, monkeypatch):
    conf, db, workspace = workspace_db(
        tmp_path,
        ai_global_daily_call_cap=2,
        ai_workspace_call_cap=10,
        openrouter_api_key="mock",
        openrouter_vision_model="example/paid",
    )
    pool = ProviderPool(conf, db)
    assert not pool.routes()
    mocked = Route("gemini", "fixture", "mock", False)
    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = list(executor.map(lambda _: pool._reserve(workspace, None, mocked, "assistant"), range(5)))
    assert sum(item is not None for item in ids) == 2
    catalog = {
        "data": [
            {
                "id": "demo/vision:free",
                "pricing": {"prompt": "0", "completion": "0", "image": "1"},
                "architecture": {"input_modalities": ["image"]},
                "supported_parameters": ["response_format"],
            }
        ]
    }
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: httpx.Response(
            200, json=catalog, request=httpx.Request("GET", "https://openrouter.ai")
        ),
    )
    assert (
        pool.capability_issue(Route("openrouter", "demo/vision:free", "mock", True))
        == "model_not_confirmed_free"
    )


def test_catalog_is_cached_and_groq_uses_ocr_for_long_pdf_and_text_for_queries(tmp_path, monkeypatch):
    config, db, workspace = workspace_db(tmp_path, groq_api_key="mock", groq_vision_model="fixture/vision")
    pool = ProviderPool(config, db)
    discoveries, calls = [], []

    def discover(url, *, headers, timeout):
        discoveries.append(url)
        assert headers == {"Authorization": "Bearer mock"}
        return httpx.Response(200, json={"data": [{"id": "fixture/vision", "context_window": 131072}]})

    def complete(route, schema, prompt, pages):
        assert route.model == "fixture/vision" and not route.vision and not pages
        calls.append(prompt)
        return '{"document_kind": "receipt"}', {}

    monkeypatch.setattr(httpx, "get", discover)
    monkeypatch.setattr(pool, "request", complete)
    pages = [Page(index, b"mock", 8, 8, "") for index in range(1, 6)]
    assert pool.generate(
        workspace, None, Extraction, "Extract", pages, [{"page": 5, "text": "Total"}], "extract"
    )[0]
    assert pool.generate(workspace, None, Extraction, "Query", [], [], "assistant")[0]
    assert discoveries == ["https://api.groq.com/openai/v1/models"]
    assert "Page 5: Total" in calls[0] and calls[1] == "Query"
    with db.session() as session:
        record = session.scalar(select(Usage).where(Usage.purpose == "extract"))
        assert record.data["fallback_reason"] == "vision_page_limit"


def test_long_backoff_skips_repeated_calls_for_model(tmp_path, monkeypatch):
    config, db, workspace = workspace_db(tmp_path, gemini_api_key="mock", gemini_model="fixture")
    pool = ProviderPool(config, db)
    monkeypatch.setattr(pool, "capability_issue", lambda *args: None)
    calls = []

    def complete(*args):
        calls.append(1)
        raise failure(429, {"retry-after": "90"})

    monkeypatch.setattr(pool, "request", complete)
    for _ in range(2):
        assert pool.generate(workspace, None, Extraction, "test", [], [], "assistant") == (
            None,
            "rate_limited",
        )
    assert len(calls) == 1


def test_unavailable_text_model_uses_the_configured_multimodal_model(tmp_path, monkeypatch):
    config, db, workspace = workspace_db(
        tmp_path,
        ai_primary_provider="groq",
        groq_api_key="fixture-key",
        groq_vision_model="fixture/vision",
        groq_text_model="fixture/retired",
        openrouter_api_key="fixture-key",
        openrouter_text_model="openrouter/free",
        openrouter_vision_model="fixture/vision:free",
    )
    pool = ProviderPool(config, db)
    calls = []
    monkeypatch.setattr(pool, "discover", lambda _: ({"fixture/vision": {"context_window": 65536}}, None))

    def complete(route, schema, prompt, pages):
        calls.append(route.model)
        assert not route.vision and not pages
        return '{"document_kind":"receipt"}', {}

    monkeypatch.setattr(pool, "request", complete)
    result, issue = pool.generate(workspace, None, Extraction, "test", [], [], "assistant")
    assert result and issue is None
    assert calls == ["fixture/vision"]
    assert [route.model for route in pool.routes(images=False) if route.provider == "openrouter"] == [
        "fixture/vision:free"
    ]
    with db.session() as session:
        usage = session.scalar(select(Usage))
        assert usage.data["fallback_reason"] == "model_unavailable"


def test_conditionally_rereads_once_and_requires_independent_evidence(monkeypatch):
    rows = [
        {"id": str(i), "page": 1, "kind": "ocr", "text": text, "score": 94, "box": [1, 1, 5, 5]}
        for i, text in enumerate(("Sample Bistro", "Date: 2025-06-13", "Currency: INR", "TOTAL INR 50.00"))
    ]
    monkeypatch.setattr(pipeline, "prepare", lambda *args: [Page(1, b"fixture", 8, 8, "")])
    monkeypatch.setattr(pipeline, "evidence", lambda *args, **kwargs: rows)
    clean = Extraction(
        merchant=Claim(value="Sample Bistro"),
        date=Claim(value="2025-06-13"),
        total=Claim(value="50.00"),
        currency=Claim(value="INR"),
        category=Claim(value="food"),
        document_kind="receipt",
        total_kind="total",
    )

    class StubPool:
        def __init__(self, initial, checked):
            self.initial, self.checked, self.calls = initial, checked, []

        def routes(self):
            return [True]

        def generate(self, workspace, receipt, schema, prompt, pages, lines, purpose):
            self.calls.append(purpose)
            return (self.checked if schema is Verification else self.initial), None

    scenarios = [
        (clean, Verification(), [], "50.00", False, None),
        (
            clean.model_copy(update={"total": None}),
            Verification(total=Claim(value="50.00")),
            ["extract", "verify"],
            "50.00",
            False,
            "selective",
        ),
        (
            clean.model_copy(update={"total": Claim(value="999.00")}),
            Verification(total=Claim(value="999.00")),
            ["extract", "verify"],
            None,
            True,
            "selective",
        ),
    ]
    for initial, checked, calls, total, review, strategy in scenarios:
        pool = StubPool(initial, checked)
        graph = pipeline.build_graph(Settings(_env_file=None), pool, lambda _: None, lambda _: None)
        result = graph.invoke(
            {"mime": "image/png", "workspace": "test", "receipt": "test", "strategy": strategy},
            context=pipeline.DocumentRuntime(b""),
        )
        json.dumps(result)
        assert pool.calls == calls
        assert result["fields"]["total"]["value"] == total
        assert result["result"]["review"] is review
