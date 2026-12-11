import itertools
from collections.abc import Callable
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .config import Settings
from .documents import Page, evidence, prepare
from .evidence import field_status, local_extract, match_fields, unresolved
from .finance import finance, supported_metadata
from .providers import EXTRACT, VERIFY, ProviderPool
from .schema import Extraction, Verification

STAGES = (
    "prepare",
    "ocr_evidence",
    "extract",
    "match_evidence",
    "validate",
    "targeted_verify",
    "recheck",
    "review",
    "historical_fx",
    "saved",
)


class State(TypedDict, total=False):
    raw: bytes
    mime: str
    workspace: str
    receipt: str
    demo: bool
    pages: list[Page]
    lines: list[dict]
    extracted: Extraction
    fields: dict
    metadata: dict
    result: dict
    source: str
    provider_error: str | None
    uncertain: list[str]
    verified_call: bool
    strategy: str


def build_graph(
    settings: Settings, providers: ProviderPool, progress: Callable[[str], None], fx: Callable[[dict], None]
):
    def prepare_node(state: State):
        progress("prepare")
        return {"pages": prepare(state["raw"], state["mime"])}

    def ocr_node(state: State):
        progress("ocr_evidence")
        return {"lines": evidence(settings, state["pages"])}

    def extract_node(state: State):
        progress("extract")
        extracted = error = None
        if not state.get("demo") and providers.routes():
            extracted, error = providers.generate(
                state["workspace"],
                state["receipt"],
                Extraction,
                EXTRACT,
                state["pages"],
                state["lines"],
                "extract",
            )
        if extracted:
            return {"extracted": extracted, "source": "model", "provider_error": None}
        if settings.public_mode and not state.get("demo") and not error:
            error = "provider_not_configured"
        return {"extracted": local_extract(state["lines"]), "source": "ocr", "provider_error": error}

    def match_node(state: State):
        progress("match_evidence")
        fields = match_fields(state["extracted"], state["lines"], state["source"])
        return {"fields": fields}

    def validate_node(state: State):
        progress("validate")
        fields = state["fields"]
        metadata = supported_metadata(state["extracted"], fields, state["lines"])
        result = finance(fields, metadata)
        uncertain = unresolved(fields)
        if fields["tax"]["status"] in ("unsupported", "conflict", "weak"):
            uncertain.append("tax")
        if "TOTAL_MISMATCH" in result["flags"] and "total" not in uncertain:
            uncertain.append("total")
        if state.get("provider_error"):
            result["flags"].append("MODEL_RETRY_AVAILABLE")
        return {"metadata": metadata, "result": result, "uncertain": uncertain}

    def route(state: State) -> str:
        if (
            state["source"] == "model"
            and not state.get("verified_call")
            and settings.max_verification_attempts
            and state.get("strategy") != "single"
            and (state["uncertain"] or state.get("strategy") == "always")
        ):
            return "targeted_verify"
        return "review" if state["result"]["flags"] else "historical_fx"

    def verify_node(state: State):
        progress("targeted_verify")
        names = state["uncertain"] or ["merchant", "date", "currency", "total", "tax"]
        reread, _ = providers.generate(
            state["workspace"],
            state["receipt"],
            Verification,
            VERIFY + "\nRequested fields: " + ", ".join(names),
            state["pages"],
            state["lines"],
            "verify",
        )
        if not reread:
            return {"verified_call": True}
        patch = {name: getattr(reread, name) for name in names if getattr(reread, name) is not None}
        proposal = state["extracted"].model_copy(update=patch)
        evaluated = match_fields(proposal, state["lines"], "model")
        accepted = {
            name: candidate for name in patch if (candidate := evaluated[name])["status"] == "supported"
        }
        fields = dict(state["fields"], **accepted)
        for name in patch.keys() - accepted.keys():
            current = fields[name]
            if current["status"] in ("missing", "unsupported", "weak"):
                readings = list(dict.fromkeys([*current["alternatives"], patch[name].value]))
                fields[name] = {
                    **field_status(reason="Targeted reread did not establish independent evidence"),
                    **{key: current[key] for key in ("quote", "page", "raw_text", "source_kind")},
                    "confidence": "low",
                    "status": "unsupported",
                    "alternatives": readings[:8],
                }
        return {"fields": fields, "verified_call": True}

    def review_node(state: State):
        progress("review")
        return {"result": {**state["result"], "review": True}}

    def fx_node(state: State):
        progress("historical_fx")
        fx(state["fields"])
        return {"result": {**state["result"], "review": bool(state["result"]["flags"])}}

    graph = StateGraph(State)
    nodes = {
        "prepare": prepare_node,
        "ocr_evidence": ocr_node,
        "extract": extract_node,
        "match_evidence": match_node,
        "validate": validate_node,
        "targeted_verify": verify_node,
        "recheck": validate_node,
        "review": review_node,
        "historical_fx": fx_node,
    }
    for name, node in nodes.items():
        graph.add_node(name, node)
    path = [START, "prepare", "ocr_evidence", "extract", "match_evidence", "validate"]
    for start, end in itertools.pairwise(path):
        graph.add_edge(start, end)
    graph.add_conditional_edges("validate", route, ["targeted_verify", "review", "historical_fx"])
    graph.add_edge("targeted_verify", "recheck")
    graph.add_conditional_edges("recheck", route, ["targeted_verify", "review", "historical_fx"])
    graph.add_edge("review", "historical_fx")
    graph.add_edge("historical_fx", END)
    return graph.compile()
