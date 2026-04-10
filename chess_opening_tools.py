"""seed.yaml 도구 계층: Lichess Explorer HTTP, 합법 수, 변 목록 정규화."""
from __future__ import annotations

import urllib.parse
from typing import Any, Literal

import chess
import httpx
from langchain_core.tools import tool

LICHESS_MASTERS_URL = "https://explorer.lichess.ovh/masters"
DEFAULT_TIMEOUT = 12.0
MAX_EXPLORER_ROWS = 40


def normalize_fen(fen: str) -> tuple[bool, str, str]:
    """FEN 문자열을 검증·정규화한다. (성공 여부, 정규화 FEN 또는 원문, 오류 메시지)"""
    raw = fen.strip()
    if not raw:
        return False, "", "FEN이 비어 있습니다."
    try:
        b = chess.Board(raw)
        return True, b.fen(), ""
    except ValueError as e:
        return False, raw, f"잘못된 FEN: {e}"


def apply_legal_move_core(fen: str, move: str) -> tuple[bool, str, str, chess.Move | None]:
    """
    SAN 또는 UCI 수를 적용한다.
    반환: (성공, 새 FEN, SAN 문자열 또는 오류 메시지, move 객체)
    """
    move = move.strip()
    if not move:
        return False, fen, "수가 비어 있습니다.", None
    try:
        board = chess.Board(fen)
    except ValueError as e:
        return False, fen, f"보드 FEN 오류: {e}", None
    try:
        m = board.parse_san(move)
    except chess.InvalidMoveError:
        try:
            m = board.parse_uci(move)
        except (chess.InvalidMoveError, ValueError):
            return False, fen, f"인식할 수 없는 수: {move}", None
    if m not in board.legal_moves:
        return False, fen, "불법 수입니다.", None
    san = board.san(m)
    board.push(m)
    return True, board.fen(), san, m


@tool
def lichess_explorer_masters(fen: str) -> str:
    """현재 FEN에 대해 Lichess 마스터 오프닝 탐색기 JSON을 가져옵니다. HTTP 오류 시 상태 코드를 반환합니다."""
    ok, norm, _ = normalize_fen(fen)
    if not ok:
        return f"INVALID_FEN: {norm}"
    q = urllib.parse.quote(norm, safe="")
    url = f"{LICHESS_MASTERS_URL}?fen={q}"
    try:
        with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
            r = client.get(url)
    except httpx.HTTPError as e:
        return f"HTTP_ERROR: {e}"
    if r.status_code != 200:
        return f"HTTP_STATUS: {r.status_code} {r.text[:200]}"
    return r.text


def _synthetic_legal_moves_json(fen: str) -> dict[str, Any]:
    """Lichess 불가 시 seed의 '합법 수' 요구를 만족시키는 로컬 대체 응답."""
    board = chess.Board(fen)
    moves: list[dict[str, Any]] = []
    for m in list(board.legal_moves)[:MAX_EXPLORER_ROWS]:
        moves.append(
            {
                "san": board.san(m),
                "white": 0,
                "draws": 0,
                "black": 0,
                "averageRating": None,
            }
        )
    return {"moves": moves, "_synthetic": True}


def fetch_lichess_masters_dict(fen: str) -> tuple[Literal["ok", "http", "parse"], dict[str, Any] | None, str]:
    """
    Lichess masters 엔드포인트를 호출한다.
    반환: (결과 코드, 파싱된 dict 또는 None, 사람이 읽는 메시지)
    일부 네트워크에서 explorer.lichess.ovh 가 401을 반환하면 로컬 합법 수 폴백을 쓴다.
    """
    ok, norm, err = normalize_fen(fen)
    if not ok:
        return "parse", None, err
    q = urllib.parse.quote(norm, safe="")
    url = f"{LICHESS_MASTERS_URL}?fen={q}"
    headers = {
        "Accept": "application/json",
        "User-Agent": "ChessOpeningVariationApp/1.0 (educational; +https://github.com/lichess-org/lila-openingexplorer)",
    }
    try:
        with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
            r = client.get(url, headers=headers)
    except httpx.HTTPError as e:
        return "http", None, str(e)
    if r.status_code in (401, 403):
        return "ok", _synthetic_legal_moves_json(norm), "lichess_http_blocked"
    if r.status_code != 200:
        return "http", None, f"HTTP {r.status_code}"
    try:
        data = r.json()
    except ValueError:
        return "parse", None, "JSON 파싱 실패"
    return "ok", data, ""


def build_variation_table(explorer_json: dict[str, Any]) -> list[dict[str, Any]]:
    """Explorer 응답에서 Streamlit 표용 행을 만든다."""
    rows: list[dict[str, Any]] = []
    moves = explorer_json.get("moves") or []
    for m in moves[:MAX_EXPLORER_ROWS]:
        if not isinstance(m, dict):
            continue
        san = m.get("san", "")
        white = m.get("white", 0) or 0
        draws = m.get("draws", 0) or 0
        black = m.get("black", 0) or 0
        total = white + draws + black
        rows.append(
            {
                "san": san,
                "white": white,
                "draws": draws,
                "black": black,
                "games": total,
                "averageRating": m.get("averageRating"),
            }
        )
    return rows


@tool
def apply_legal_move(fen: str, move: str) -> str:
    """SAN 또는 UCI 수를 합법 여부와 함께 적용합니다. 성공 시 NEW_FEN: 로 시작하는 문자열을 반환합니다."""
    ok, new_fen, msg, _ = apply_legal_move_core(fen, move)
    if ok:
        return f"OK: {msg} | NEW_FEN: {new_fen}"
    return f"FAIL: {msg}"
