import itertools
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .config import Settings
from .documents import Page, evidence, prepare
from .evidence import field_status, local_extract, match_fields, source_payment_kind, unresolved
from .finance import finance, supported_metadata
from .providers import EXTRACT, VERIFY, ProviderPool
from .schema import CORE, Extraction, Verification, normalize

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


@dataclass
class DocumentRuntime:
    raw: bytes
    pages: list[Page] = field(default_factory=list)


class State(TypedDict, total=False):
    mime: str
    workspace: str
    receipt: str
    demo: bool
    ocr_only: bool
    lines: list[dict]
    extracted: dict
    fields: dict
    metadata: dict
    result: dict
    source: str
    provider_error: str | None
    uncertain: list[str]
    verified_call: bool
    verification_error: str | None
    strategy: str
    private_payment: bool


def build_graph(
    settings: Settings, providers: ProviderPool, progress: Callable[[str], None], fx: Callable[[dict], None]
):
    def prepare_node(state: State, runtime: Runtime[DocumentRuntime]):
        progress("prepare")
        runtime.context.pages = prepare(runtime.context.raw, state["mime"])
        return {}

    def ocr_node(state: State, runtime: Runtime[DocumentRuntime]):
        progress("ocr_evidence")
        return {
            "lines": evidence(
                settings, runtime.context.pages, payment_image=state["mime"] != "application/pdf"
            )
        }

    def extract_node(state: State, runtime: Runtime[DocumentRuntime]):
        progress("extract")
        extracted = error = None
        lines = state["lines"]
        local = local_extract(lines)
        payment = source_payment_kind(lines) in ("payment", "history")
        local_only = state.get("demo") or state.get("ocr_only")
        pages = runtime.context.pages
        prompt = EXTRACT
        fields = match_fields(local, lines, "ocr")
        if payment:
            # Send only eligible parsed claims for a recognizable payment. Raw text can contain
            # account identifiers, and an image mask cannot reliably identify all QR/PII regions.
            safe_lines = [
                {"page": claim.page, "text": f"{name}: {claim.value}"}
                for name in CORE
                if (claim := getattr(local, name)) is not None
            ]
            if not unresolved(fields) or not safe_lines or local.document_kind == "history":
                local_only = True
            pages, lines = [], safe_lines
            prompt += "\nThis payment input contains filtered OCR claims only. Leave unlisted values null."
        elif not local_only and not state.get("strategy"):
            metadata = supported_metadata(local, fields, lines)
            validation = finance(fields, metadata)
            local_only = not validation["flags"] and validation["tax_summary"]["status"] not in (
                "conflict",
                "partial",
            )
        if not local_only and providers.routes():
            extracted, error = providers.generate(
                state["workspace"],
                state["receipt"],
                Extraction,
                prompt,
                pages,
                lines,
                "extract",
            )
        if extracted:
            return {
                "extracted": extracted.model_dump(mode="json"),
                "source": "model",
                "provider_error": None,
                "private_payment": payment,
            }
        if settings.public_mode and not local_only and not error:
            error = "provider_not_configured"
        return {
            "extracted": local.model_dump(mode="json"),
            "source": "ocr",
            "provider_error": error,
        }

    def match_node(state: State):
        progress("match_evidence")
        fields = match_fields(Extraction.model_validate(state["extracted"]), state["lines"], state["source"])
        return {"fields": fields}

    def validate_node(state: State):
        progress("validate")
        fields = state["fields"]
        metadata = supported_metadata(Extraction.model_validate(state["extracted"]), fields, state["lines"])
        result = finance(fields, metadata)
        uncertain = unresolved(fields)
        if (
            result["tax_summary"]["status"] == "conflict"
            or fields["tax"]["status"] in ("unsupported", "conflict", "weak")
            and result["tax_summary"]["effective"] is None
        ):
            uncertain.append("tax")
        if "TOTAL_MISMATCH" in result["flags"] and "total" not in uncertain:
            uncertain.append("total")
        return {"metadata": metadata, "result": result, "uncertain": uncertain}

    def route(state: State) -> str:
        if (
            state["source"] == "model"
            and not state.get("private_payment")
            and not state.get("verified_call")
            and settings.max_verification_attempts
            and state.get("strategy") != "single"
            and (state["uncertain"] or state.get("strategy") == "always")
        ):
            return "targeted_verify"
        return "review" if state["result"]["flags"] else "historical_fx"

    def verify_node(state: State, runtime: Runtime[DocumentRuntime]):
        progress("targeted_verify")
        names = state["uncertain"] or ["merchant", "date", "currency", "total", "tax"]
        page_refs = {state["fields"][name]["page"] for name in names}
        candidates = [page for page in runtime.context.pages if page.index in page_refs]
        pages = candidates if None not in page_refs and candidates else runtime.context.pages
        sent = {page.index for page in pages}
        lines = [line for line in state["lines"] if line["page"] in sent]
        reread, error = providers.generate(
            state["workspace"],
            state["receipt"],
            Verification,
            VERIFY
            + "\nRequested fields: "
            + ", ".join(names)
            + "\nOriginal page numbers, in input order: "
            + ", ".join(str(page.index) for page in pages),
            pages,
            lines,
            "verify",
        )
        if not reread:
            return {"verified_call": True, "verification_error": error}
        patch = {name: getattr(reread, name) for name in names if getattr(reread, name) is not None}
        proposal = Extraction.model_validate(state["extracted"]).model_copy(update=patch)
        evaluated = match_fields(proposal, state["lines"], "model")
        accepted = {
            name: candidate for name in patch if (candidate := evaluated[name])["status"] == "supported"
        }
        fields = dict(state["fields"], **accepted)
        for name in patch.keys() - accepted.keys():
            current = fields[name]
            if (
                current["status"] in ("missing", "unsupported", "weak")
                and (value := normalize(name, patch[name].value)) is not None
            ):
                readings = list(dict.fromkeys([*current["alternatives"], value]))
                candidates = list(dict.fromkeys([*current.get("ai_candidates", []), value]))
                fields[name] = {
                    **field_status(reason="Targeted reread did not establish independent evidence"),
                    **{key: current[key] for key in ("quote", "page", "raw_text", "source_kind")},
                    "confidence": "low",
                    "status": "unsupported",
                    "alternatives": readings[:8],
                    "ai_candidates": candidates[:8],
                }
        extracted = Extraction.model_validate(state["extracted"]).model_copy(
            update={name: patch[name] for name in accepted}
        )
        return {"fields": fields, "extracted": extracted.model_dump(), "verified_call": True}

    def review_node(state: State):
        progress("review")
        return {"result": {**state["result"], "review": True}}

    def fx_node(state: State):
        progress("historical_fx")
        fx(state["fields"])
        return {"result": {**state["result"], "review": bool(state["result"]["flags"])}}

    graph = StateGraph(State, context_schema=DocumentRuntime)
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
