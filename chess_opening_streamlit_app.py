"""seed.yaml: Streamlit — 체스 오프닝 바리에이션 탐색 (LangGraph + Lichess)."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chess
import chess.svg
import streamlit as st
import streamlit.components.v1 as components

from chess_opening_graph import compile_opening_app, default_initial_state

st.set_page_config(page_title="오프닝 바리에이션 (LangGraph)", page_icon="♟️")
st.title("체스 오프닝 바리에이션")
st.caption("FEN·수(SAN/UCI) → LangGraph → Lichess 마스터 탐색기 — seed.yaml 구현")

if "fen" not in st.session_state:
    st.session_state.fen = chess.Board().fen()
if "san_history" not in st.session_state:
    st.session_state.san_history = []
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "graph" not in st.session_state:
    st.session_state.graph = compile_opening_app()
if "last_annotate" not in st.session_state:
    st.session_state.last_annotate = ""
if "last_status" not in st.session_state:
    st.session_state.last_status = ""
if "last_rows" not in st.session_state:
    st.session_state.last_rows = []
if "last_error_code" not in st.session_state:
    st.session_state.last_error_code = "none"

graph = st.session_state.graph

with st.sidebar:
    st.header("세션")
    if st.button("새 스레드 (thread_id 갱신)"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.san_history = []
        st.session_state.fen = chess.Board().fen()
        st.session_state.last_annotate = ""
        st.session_state.last_status = ""
        st.rerun()
    st.text_input("thread_id (읽기 전용)", value=st.session_state.thread_id, disabled=True)
    use_llm = st.checkbox("LLM 요약 (gpt-5-mini)", value=False)

col_a, col_b = st.columns([1, 1.1])
with col_a:
    st.subheader("포지션")
    fen_input = st.text_area("FEN", value=st.session_state.fen, height=88, key="fen_area")
    move_in = st.text_input("수 (비우면 현재 FEN만 탐색)", placeholder="예: e4 또는 e2e4", key="move_input")

with col_b:
    st.subheader("보드")
    try:
        b = chess.Board(fen_input.strip() or st.session_state.fen)
        svg = chess.svg.board(b, size=320)
        components.html(svg, height=360, scrolling=False)
    except ValueError:
        st.warning("현재 FEN으로 보드를 그릴 수 없습니다.")

if st.session_state.last_status:
    st.info(st.session_state.last_status)

run = st.button("탐색 실행 (그래프 invoke)", type="primary")

if run:
    payload = default_initial_state(
        fen=fen_input,
        user_move=move_in or "",
        thread_id=st.session_state.thread_id,
        use_llm=use_llm,
    )
    payload["fen"] = fen_input.strip() or st.session_state.fen
    payload["san_history"] = list(st.session_state.san_history)

    cfg = {"configurable": {"thread_id": st.session_state.thread_id}}
    with st.spinner("LangGraph 실행 중…"):
        out = graph.invoke(payload, cfg)

    st.session_state.fen = out.get("fen", st.session_state.fen)
    st.session_state.san_history = list(out.get("san_history") or [])
    st.session_state.last_annotate = out.get("annotate_note") or ""
    st.session_state.last_status = out.get("status_message", "완료")

    rows = out.get("explorer_variant_rows") or []
    st.session_state.last_rows = rows
    st.session_state.last_error_code = out.get("last_error_code", "none")

    st.rerun()

rows = st.session_state.get("last_rows") or []
if rows:
    st.dataframe(rows, use_container_width=True, hide_index=True)
err = st.session_state.get("last_error_code", "none")
if err != "none" and not rows:
    st.warning(f"오류 코드: `{err}`")

if st.session_state.last_annotate:
    st.markdown("#### LLM 요약")
    st.markdown(st.session_state.last_annotate)

if st.session_state.san_history:
    st.caption("적용된 수: " + " ".join(st.session_state.san_history))

with st.expander("도구 (seed / LangChain `@tool`)"):
    st.code(
        "lichess_explorer_masters, apply_legal_move — chess_opening_tools.py",
        language="text",
    )
