# 체스 오프닝 바리에이션 앱 — 구현 계획 (`seed.yaml` 기준)

## 목표

Streamlit에서 FEN·수(SAN/UCI) 입력 → LangGraph가 검증·Lichess Explorer 호출·분기·(선택) LLM 요약 → 바리에이션 표 및 오류 메시지.

## 단계별 계획

| 단계 | 내용 | 산출물 |
|------|------|--------|
| 1 | 의존성: `python-chess`, `httpx` | `requirements.txt` |
| 2 | 도구 계층: FEN 정규화·합법 수 적용·Lichess HTTP·표 변환 | `chess_opening_tools.py` |
| 3 | LangGraph: `ingest` → `fetch` ↔ 재시도 → `build` → (선택) `annotate` → `finalize` | `chess_opening_graph.py` |
| 4 | UI: FEN/수 입력, `graph.invoke` + `MemorySaver` + `thread_id`, 보드 SVG, 표 | `chess_opening_streamlit_app.py` |
| 5 | 로컬 스모크 테스트 | `python -c "..."` |

## To-do 체크리스트

- [x] `requirements.txt`에 `python-chess`, `httpx` 반영
- [x] Lichess `masters` 엔드포인트로 FEN 쿼리·JSON 파싱 (401 등 시 합법 수 폴백)
- [x] `ingest_move`: 불법 FEN/불법 수 → `illegal_move`
- [x] `fetch`: HTTP 실패 시 `retry_count`로 최대 3회 시도
- [x] `build`: `moves` 비면 `empty_explorer`
- [x] `annotate`: `gpt-5-mini`만, 샘플링 파라미터 없음 (선택 토글)
- [x] Streamlit에서 `thread_id` 고정 + checkpointer
- [x] 기존 `react_agent_*` 파일은 변경 최소(별도 앱 엔트리)

## 실행 방법

```bash
pip install -r requirements.txt
streamlit run chess_opening_streamlit_app.py
```

일부 네트워크에서 `explorer.lichess.ovh` 가 HTTP 401을 반환할 수 있다. 이 경우 `chess_opening_tools.fetch_lichess_masters_dict`가 **python-chess 합법 수**로 대체 응답을 만들며, UI 상태 메시지에 `[폴백]` 안내가 붙는다.

(또는 프로젝트 루트에서 `python -m streamlit run chess_opening_streamlit_app.py`)

## 참고

- `seed.yaml` — ontology 필드·인수 조건
- `seed_report.html` — 외부 API·도구 목록·Mermaid 흐름
