import json
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select

from receiptor import pipeline
from receiptor.config import Settings
from receiptor.db import Database, Usage, Workspace, new_token
from receiptor.documents import Page
from receiptor.providers import ProviderPool, Route, failure
from receiptor.schema import Claim, Extraction, Verification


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
    assert not pool.eligible(Route("openrouter", "demo/vision:free", "mock", True))


def test_conditionally_rereads_once_and_requires_independent_evidence(monkeypatch):
    rows = [
        {"id": str(i), "page": 1, "kind": "ocr", "text": text, "score": 94, "box": [1, 1, 5, 5]}
        for i, text in enumerate(("Sample Bistro", "Date: 2025-06-13", "Currency: INR", "TOTAL INR 50.00"))
    ]
    monkeypatch.setattr(pipeline, "prepare", lambda *args: [Page(1, b"fixture", 8, 8, "")])
    monkeypatch.setattr(pipeline, "evidence", lambda *args: rows)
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
        (clean, Verification(), ["extract"], "50.00", False),
        (
            clean.model_copy(update={"total": None}),
            Verification(total=Claim(value="50.00")),
            ["extract", "verify"],
            "50.00",
            False,
        ),
        (
            clean.model_copy(update={"total": Claim(value="999.00")}),
            Verification(total=Claim(value="999.00")),
            ["extract", "verify"],
            None,
            True,
        ),
    ]
    for initial, checked, calls, total, review in scenarios:
        pool = StubPool(initial, checked)
        graph = pipeline.build_graph(Settings(_env_file=None), pool, lambda _: None, lambda _: None)
        result = graph.invoke(
            {"mime": "image/png", "workspace": "test", "receipt": "test"},
            context=pipeline.DocumentRuntime(b""),
        )
        json.dumps(result)
        assert pool.calls == calls
        assert result["fields"]["total"]["value"] == total
        assert result["result"]["review"] is review
