"""seed.yaml: LangGraph StateGraph — 검증 → Lichess → 재시도 → 표 → (선택) 요약."""
from __future__ import annotations

import os
from typing import Any, Literal, TypedDict

import chess
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from chess_opening_tools import (
    apply_legal_move_core,
    build_variation_table,
    fetch_lichess_masters_dict,
    normalize_fen,
)

MAX_FETCH_ATTEMPTS = 3  # ingest 직후 retry_count 기준 0,1,2까지 재시도


class OpeningState(TypedDict, total=False):
    fen: str
    san_history: list[str]
    user_input_move: str
    explorer_variant_rows: list[dict[str, Any]]
    last_error_code: Literal["none", "illegal_move", "http_error", "empty_explorer"]
    retry_count: int
    thread_id: str
    status_message: str
    annotate_note: str
    use_llm_annotate: bool
    explorer_raw: dict[str, Any] | None
    _fetch_http_detail: str


def _ingest_move(state: OpeningState) -> dict[str, Any]:
    fen = state.get("fen") or chess_start_fen()
    move = (state.get("user_input_move") or "").strip()
    ok_f, norm_f, err_f = normalize_fen(fen)
    if not ok_f:
        return {
            "fen": fen,
            "san_history": list(state.get("san_history") or []),
            "last_error_code": "illegal_move",
            "status_message": err_f,
            "explorer_variant_rows": [],
            "explorer_raw": None,
            "annotate_note": "",
            "retry_count": 0,
        }
    base = norm_f
    hist = list(state.get("san_history") or [])
    if move:
        ok, new_fen, msg, _ = apply_legal_move_core(base, move)
        if not ok:
            return {
                "fen": base,
                "san_history": hist,
                "last_error_code": "illegal_move",
                "status_message": msg,
                "explorer_variant_rows": [],
                "explorer_raw": None,
                "annotate_note": "",
                "retry_count": 0,
            }
        return {
            "fen": new_fen,
            "san_history": hist + [msg],
            "last_error_code": "none",
            "status_message": "",
            "explorer_variant_rows": [],
            "explorer_raw": None,
            "annotate_note": "",
            "retry_count": 0,
        }
    return {
        "fen": base,
        "san_history": hist,
        "last_error_code": "none",
        "status_message": "",
        "explorer_variant_rows": [],
        "explorer_raw": None,
        "annotate_note": "",
        "retry_count": 0,
    }


def chess_start_fen() -> str:
    return chess.Board().fen()


def _fetch_lichess(state: OpeningState) -> dict[str, Any]:
    code, data, msg = fetch_lichess_masters_dict(state["fen"])
    if code == "ok" and isinstance(data, dict):
        return {"explorer_raw": data, "_fetch_http_detail": ""}
    return {"explorer_raw": None, "_fetch_http_detail": msg or "알 수 없는 HTTP 오류"}


def _bump_retry(state: OpeningState) -> dict[str, Any]:
    return {"retry_count": int(state.get("retry_count") or 0) + 1}


def _http_fail(state: OpeningState) -> dict[str, Any]:
    return {
        "last_error_code": "http_error",
        "status_message": state.get("_fetch_http_detail", "HTTP 오류"),
        "explorer_variant_rows": [],
        "explorer_raw": None,
    }


def _build_table(state: OpeningState) -> dict[str, Any]:
    raw = state.get("explorer_raw")
    if not isinstance(raw, dict):
        return {
            "explorer_variant_rows": [],
            "last_error_code": "empty_explorer",
            "status_message": "탐색기 응답이 비어 있습니다.",
            "explorer_raw": None,
        }
    rows = build_variation_table(raw)
    if not rows:
        return {
            "explorer_variant_rows": [],
            "last_error_code": "empty_explorer",
            "status_message": "이 포지션에 등록된 다음 수 통계가 없습니다.",
            "explorer_raw": None,
        }
    prefix = ""
    if raw.get("_synthetic"):
        prefix = "[폴백] Lichess 탐색기에 연결되지 않아 합법 수만 표시합니다. "
    return {
        "explorer_variant_rows": rows,
        "last_error_code": "none",
        "status_message": prefix + f"후보 {len(rows)}개",
        "explorer_raw": None,
    }


def _annotate(state: OpeningState) -> dict[str, Any]:
    rows = state.get("explorer_variant_rows") or []
    if not rows:
        return {"annotate_note": ""}
    if not os.getenv("OPENAI_API_KEY"):
        return {"annotate_note": "(OPENAI_API_KEY 없음 — LLM 요약 생략)"}
    llm = ChatOpenAI(model="gpt-5-mini")
    top = rows[:8]
    human = HumanMessage(
        content=(
            "아래는 Lichess 마스터 오프닝 탐색기의 '다음 수' 통계 일부다. "
            "한국어로 2~4문장만 요약하라. 목록에 없는 수를 새로 제안하거나 "
            "구체적인 착법을 추가로 쓰지 마라.\n\n"
            + repr(top)
        )
    )
    out = llm.invoke([human])
    return {"annotate_note": (out.content or "").strip()}


def _finalize(state: OpeningState) -> dict[str, Any]:
    code = state.get("last_error_code") or "none"
    if code == "illegal_move":
        return {"status_message": state.get("status_message") or "불법 수 또는 FEN 오류"}
    if code == "http_error":
        return {"status_message": state.get("status_message") or "탐색기 HTTP 오류"}
    if code == "empty_explorer":
        return {"status_message": state.get("status_message") or "표시할 변이 없습니다."}
    return {"status_message": state.get("status_message") or "완료"}


def route_after_ingest(state: OpeningState) -> Literal["finalize", "fetch"]:
    if state.get("last_error_code") == "illegal_move":
        return "finalize"
    return "fetch"


def route_after_fetch(state: OpeningState) -> Literal["build", "bump_retry", "http_fail"]:
    if state.get("explorer_raw") is not None:
        return "build"
    if int(state.get("retry_count") or 0) < MAX_FETCH_ATTEMPTS - 1:
        return "bump_retry"
    return "http_fail"


def route_after_build(state: OpeningState) -> Literal["annotate", "finalize"]:
    if state.get("last_error_code") == "empty_explorer":
        return "finalize"
    if state.get("use_llm_annotate"):
        return "annotate"
    return "finalize"


def build_opening_graph() -> StateGraph:
    g = StateGraph(OpeningState)
    g.add_node("ingest_move", _ingest_move)
    g.add_node("fetch_lichess", _fetch_lichess)
    g.add_node("bump_retry", _bump_retry)
    g.add_node("http_fail", _http_fail)
    g.add_node("build_table", _build_table)
    g.add_node("annotate", _annotate)
    g.add_node("finalize", _finalize)

    g.add_edge(START, "ingest_move")
    g.add_conditional_edges(
        "ingest_move",
        route_after_ingest,
        {"finalize": "finalize", "fetch": "fetch_lichess"},
    )
    g.add_conditional_edges(
        "fetch_lichess",
        route_after_fetch,
        {"build": "build_table", "bump_retry": "bump_retry", "http_fail": "http_fail"},
    )
    g.add_edge("bump_retry", "fetch_lichess")
    g.add_edge("http_fail", "finalize")
    g.add_conditional_edges(
        "build_table",
        route_after_build,
        {"annotate": "annotate", "finalize": "finalize"},
    )
    g.add_edge("annotate", "finalize")
    g.add_edge("finalize", END)
    return g


def compile_opening_app():
    memory = MemorySaver()
    return build_opening_graph().compile(checkpointer=memory)


def default_initial_state(
    fen: str | None,
    user_move: str,
    thread_id: str,
    use_llm: bool,
) -> OpeningState:
    b = chess.Board()
    start = fen.strip() if fen and fen.strip() else b.fen()
    return {
        "fen": start,
        "san_history": [],
        "user_input_move": user_move,
        "explorer_variant_rows": [],
        "last_error_code": "none",
        "retry_count": 0,
        "thread_id": thread_id,
        "status_message": "",
        "annotate_note": "",
        "use_llm_annotate": use_llm,
        "explorer_raw": None,
        "_fetch_http_detail": "",
    }
