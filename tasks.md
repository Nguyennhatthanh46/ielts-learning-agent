# KẾ HOẠCH CÔNG VIỆC CHI TIẾT (`TASKS`)
## HỆ THỐNG IELTS LEARNING AGENT (ACADEMIC) — PHẠM VI `P1`

> **Nguồn sự thật:** [spec.md](file:///d:/ILA/spec.md) (`P1` scope), [plan.md](file:///d:/ILA/plan.md) (`16` module backend phẳng, `11` tệp frontend phẳng, `01` CLI `scripts/prepare_assets.py`), [constitution.md](file:///d:/ILA/constitution.md) (`SDD` + `Ponytail Ultra`) và [docs/team_roles.md](file:///d:/ILA/docs/team_roles.md).
> **Quy ước thực thi:** (1) Mọi prompt/skill/comment mã nguồn viết bằng **tiếng Anh**; UI và báo cáo mặc định **tiếng Việt**; (2) Chỉ đánh dấu `[x]` khi toàn bộ `pytest` / `vitest` liên quan đạt `100%` (Bước 5–7 SDD); (3) Các tập dữ liệu tĩnh trong `data/bank/`, `data/knowledge/{plagiarism_corpus,vn_error_notes}` và `evals/datasets/{writing_benchmark,speaking_benchmark,plagiarism_and_offtopic,rl_validator_trap}` mặc định được cung cấp sẵn (offline tests luôn dùng `tmp_path` + fixture độc lập, `0` quota API); riêng `evals/datasets/security_redteam.jsonl` được tạo mới sạch trong `T17` khớp bộ tài khoản `demo_seed.json`; (4) Các mốc kiểm chứng live sớm (`T06`, `T08`, `T12`) và nghiệm thu đầy đủ (`T21`) yêu cầu `.env` có `GEMINI_API_KEY`.

---

## BẢNG TỔNG HỢP TIẾN ĐỘ & PHỤ THUỘC (`DAG`)

| Mã | Tên Task | Giai đoạn | Phụ trách chính | Phụ thuộc | Trạng thái | Ghi chú kiểm thử |
| :-: | :--- | :---: | :--- | :--- | :-: | :--- |
| `T01` | Khởi tạo dự án & Cấu hình (`config.py`) | P1 | Nguyễn Nhật Thành | — | `[x]` | `9/9 passed` (`test_config.py`) |
| `T02` | Hợp đồng dữ liệu & Request/Response Models (`schemas.py`) | P1 | Trần Khôi Nguyên | `T01` | `[x]` | `180/180 passed` (`test_schemas.py`); đã siết bất biến & thêm `escalation_payload` vào `AttemptDetail` |
| `T03` | Bộ tính toán tất định (`deterministic.py`) & Parity Fixture | P1 | Hồ Văn Thành | `T02` | `[x]` | `31/31 passed` (`test_deterministic.py`); hồi quy `260/260` |
| `T04` | SQLite WAL, 11 bảng, 3 Triggers, `SqliteSaver`, Seed & Retention (`db.py`) | P1 | Trần Khôi Nguyên | `T02` | `[x]` | `30/30 passed` (`test_db.py`); đã vá bug ngoặc dòng 295 & bổ sung `escalation_payload` seed |
| `T05` | RBAC, Media Guard, Nonce-XML, Sanitizer & Audit (`security.py`) | P1 | Lê Thiện | `T04` | `[x]` | `43/43 passed` (`test_security.py`); hồi quy `303/303` |
| `T06` | Gemini Client, Embed 768, TTS & `FakeLLMClient` (`llm.py`) | P2 | Lê Thiện | `T02` | `[x]` | `15/15 passed` (`test_llm.py`: gồm `response_json_schema` & `429 RetryInfo` backoff) + `3/3 passed` live (`test_live_smoke.py`); hồi quy `555/555` |
| `T07` | Ngân hàng đề & Kho tri thức `.npz` (`knowledge.py`) | P2 | Nguyễn Phước Thiện *(+ Lê Thiện)* | `T03`, `T05`, `T06` | `[x]` | `12/12 passed` (`test_knowledge.py`); hồi quy `328/328` |
| `T08` | CLI chuẩn bị tài nguyên (`scripts/prepare_assets.py`) | P2 | Nguyễn Phước Thiện | `T04`, `T07` | `[x]` | `8/8 passed` (`test_prepare_assets.py`); `--descriptors` (`120` đoạn sạch) & `--placement-profiles` (`12` hồ sơ); hồi quy `336/336` |
| `T09` | 04 Kỹ năng tái sử dụng (`skills/*`) | P2 | Hồ Văn Thành *(+ Phước Thiện, Lê Thiện, Khôi Nguyên)* | `T01` | `[x]` | `27/27 passed` (`test_skills.py`); đủ 4 skills (`0%` overlap evals); hồi quy `353/353` |
| `T10a` | Lõi Harness: `ToolGateway`, `LoopDetector`, `RunTracer`, `AttemptService` | P2 | Hồ Văn Thành | `T05`, `T07`, `T09` | `[x]` | `11/11 passed` (`test_tool_gateway.py`: 6, `test_harness.py`: 5) |
| `T10b` | Trợ lý Hội thoại `AssistantAgent` (`harness.py`) | P2 | Hồ Văn Thành | `T10a` | `[x]` | `8/8 passed` (`test_assistant_agent.py`); hồi quy `372/372` |
| `T11` | `UC-05` Bộ nhớ điểm yếu & Kế hoạch học (`uc05_memory_plan.py`) | P3 | Trần Khôi Nguyên | `T10a` | `[x]` | `100/100 passed` (`test_uc05_memory_plan.py`); hồi quy `472/472` |
| `T12` | `UC-02` Chấm Writing chuẩn & Hậu kiểm dùng chung (`uc02_writing.py`) | P3 | Lê Thiện | `T11` | `[x]` | `13/13 passed` (`test_uc02_writing.py`: `EC-02.1..02.6`, `SEC-01/03/04`, bài `≤ 20` từ `0` LLM, `failed→retry-scoring`) + `1/1 passed` live 6 bài benchmark (`MAE=0.417`, `±0.5: 6/6`, `±1.0: 6/6`, `0` retry); hồi quy `512/512` |
| `T13` | `UC-07` Hội đồng song song & Moderator (`uc07_council.py`) | P3 | Hồ Văn Thành | `T12` | `[x]` | `9/9 passed` (`test_uc07_council.py`: `EC-07.1..07.5`, cách ly ngữ cảnh, bài `≤ 20` từ `0` LLM, `examiner_failure`, `out_of_range_justification`, `failed→retry-scoring`); hồi quy `529/529` |
| `T14` | `UC-01` Kiểm tra đầu vào thích ứng (`uc01_placement.py`) | P3 | Nguyễn Nhật Thành | `T11` | `[x]` | `13/13 passed` (`test_uc01_placement.py`); hồi quy `491/491` |
| `T15a` | `UC-03` Speaking Mock 3 phần & Chấm Transcript (`uc03_speaking.py`) | P3 | Nguyễn Phước Thiện | `T11` | `[x]` | `7/7 passed` (`test_uc03_speaking.py`: `EC-03.1..03.5`, `SEC-05`, procedural cap `8`, `failed→retry-scoring`, seed fallback semantic dedup); hồi quy `555/555` |
| `T15b` | `UC-04` Sinh đề 2 lớp + TTS & Luyện tập R/L (`uc04_reading_listening.py`) | P3 | Nguyễn Phước Thiện | `T11` | `[x]` | `8/8 passed` (`test_uc04_rl.py`: `EC-04.1..04.5`, `SEC-02`, lọc `≤ 20%`, `422`, `502 TTS`); hồi quy `499/499` |
| `T16` | `UC-10` LangGraph + `SqliteSaver` Báo cáo & Duyệt điểm (`uc10_report_review.py`) | P3 | Lê Thiện | `T11` | `[x]` | `9/9 passed` (`test_uc10_report_review.py`: `EC-10.1..10.5`, `preview` ẩn điểm `pending_review`, ranh giới tuần UTC+7, duyệt trước khi mở báo cáo, `DISCLAIMER_TEACHER`, Node 1 không chạy lại khi resume, Task 1 `Override` & `StudyPlan` `activity_id`); hồi quy `552/552` |
| `T17` | FastAPI Host (`app.py`), `security_redteam.jsonl` & Kiểm thử `SEC-01..07` | P3 | Nguyễn Nhật Thành | `T10b`, `T12`, `T13`, `T14`, `T15a`, `T15b`, `T16` | `[x]` | `9/9 passed` (`test_api_routes.py`: 39 sync `def` routes, Contracts A/B/C, RBAC `/api/runs`, `/api/system/metrics`, `/api/media/*`) + `8/8 passed` (`test_security_redteam.py`: `SEC-01..07`); hồi quy `547/547` |
| `T18` | Khung Frontend SPA, `textParity.ts`, `api.ts` & Shared Components | P4 | Hồ Văn Thành | `T02`, `T03` | `[x]` | `14/14 passed` (`textParity.test.ts`: 3 = 100% parity `text_parity.json`, `components.test.tsx`: 11); `tsc --noEmit` & `vite build` xanh; hồi quy backend `547/547` |
| `T19a` | Trang `PlacementPage.tsx` (`UC-01`) | P4 | Nguyễn Nhật Thành | `T17`, `T18` | `[x]` | `5/5 passed` (`PlacementPage.test.tsx`), hồi quy frontend `19/19`; `tsc --noEmit` & `vite build` xanh |
| `T19b` | Trang `ReadingListeningPage.tsx` (`UC-04`) | P4 | Nguyễn Phước Thiện | `T17`, `T18` | `[x]` | `tsc --noEmit` xanh, `vitest 19/19`, `vite build` xanh; ẩn script/đáp án trước nộp & hiện 3 chủ đề gợi ý khi `TOPIC_REJECTED` |
| `T19c` | Trang `WritingPage.tsx` (`UC-02`, `UC-07`) | P4 | Hồ Văn Thành | `T17`, `T18` | `[x]` | `4/4 passed` (`WritingPage.test.tsx`: Task 1 CSV+chart, Unicode span highlight, Hội đồng A/B/Moderator & ẩn điểm `pending_review`, `422→retry-scoring`); hồi quy frontend `23/23`, `tsc --noEmit` & `vite build` xanh; hồi quy backend `551/551` |
| `T19d` | Trang `SpeakingPage.tsx` (`UC-03`) | P4 | Nguyễn Phước Thiện | `T17`, `T18` | `[x]` | `tsc --noEmit` xanh, `vitest 19/19`, `vite build` xanh; khôi phục `prep_seconds_remaining` sau reload, `Pronunciation = not_assessed`, `retry-scoring` |
| `T19e` | Trang `PlanProgressPage.tsx` (`UC-05`, `UC-10`) | P4 | Trần Khôi Nguyên | `T17`, `T18` | `[x]` | `tsc --noEmit` sạch; Vitest 40/40 (PlanProgressPage 16, App.plan 1); `npm run build` OK |
| `T19f` | Trang `TeacherPage.tsx` (`UC-10`, Metrics) | P4 | Lê Thiện | `T17`, `T18` | `[x]` | `6/6 passed` (`TeacherPage.test.tsx`: gói bàn giao 3 phần, khóa cứng `Approve` khi `band === null`, `Override` Task 1/Task 2/Speaking + `reason`, `Reject` qua `ConfirmModal`, báo cáo lớp + tra cứu học viên & 5 KPI hệ thống); hồi quy frontend `46/46`, `tsc --noEmit` & `npm run build` xanh; hồi quy backend `552/552` |
| `T20` | Khung Đánh giá Tự động & Hồi quy (`evals/metrics.py`, `evals/run_all.py`) | P5 | Nguyễn Nhật Thành | `T08`, `T17` | `[x]` | `4/4 passed` (`test_evals.py`: đủ chỉ số `spec.md` §5.2, JSONL cache, `evals.run_all --version v2 --compare v1 --mock` xuất JSON/MD & `7/7` trace ẩn danh `0` rò rỉ); hồi quy backend `551/551` |
| `T21` | Live Smoke, Evals Live, Tài liệu & Bàn giao (`README`, `AGENTS`, `traces/`) | P5 | Lê Thiện *(+ cả nhóm)* | `T19a`..`T19f`, `T20` | `[x]` | `prepare_assets.py` (`120` descriptors, `14/14` `.wav`, `knowledge_index.npz`, `12` profiles); `pytest -m live_api` `4/4 passed`; `evals.run_all --version v2 --compare v1 --live` hoàn tất (điền Bảng `5.1..5.4` & phân tích `UC-07` vào `docs/architecture.md`, xuất `7/7` trace ẩn danh `traces/*.json`, tạo `AGENTS.md`, đồng bộ `README.md`); hồi quy backend `555/555` + frontend `46/46` + `vite build` xanh |

*(Nhánh chạy song song không xung đột: `{T03, T04, T06, T09}` sau `T02`; `{T10b, T11, T18}` sau `T10a` — ưu tiên `T09→T10a` mở khóa `T11` trước `T18`; `{T12→T13, T14, T15a, T15b, T16}` sau `T11`; `T19a..T19f` song song sau `T17` & `T18`.)*

---

## HỢP ĐỒNG KIỂM THỬ (`TEST CONTRACT` — ĐẦU VÀO BƯỚC 5 SDD)

Mọi bài kiểm thử (`tests/`) và mã nguồn (`backend/`, `frontend/`) tuân thủ thống nhất 3 hợp đồng dưới đây để không phải tự suy diễn:

### A. Bảng Chuẩn `HTTP Status ↔ error_code` (định dạng lỗi `{error_code, message_vi, details}`)

| HTTP | `error_code` | Tình huống áp dụng | Trường bắt buộc trong `details` |
| :-: | :--- | :--- | :--- |
| `400` | `INVALID_INPUT` | Lỗi Pydantic/JSON (`RequestValidationError`), văn bản rỗng/`< 85%` ASCII, `exam_date < today_vn + 2`, thiếu `confirmed=true`, `PATCH weakness > 200` ký tự, `Override`/`Reject` thiếu `reason` hoặc sai tiêu chí | `{}` hoặc `{"errors": [...]}` |
| `400` | `TOPIC_REJECTED` | Chủ đề sinh đề `UC-04` nhạy cảm / vi phạm an toàn | `{"suggested_topics": [str, str, str]}` |
| `401` | `UNAUTHENTICATED` | Thiếu header `X-Demo-User` hoặc `user_id` không tồn tại trong DB | `{}` |
| `403` | `ACCESS_DENIED` | Vi phạm RBAC (chéo học viên, chéo lớp, `learner` gọi `/api/teacher/*` hoặc `/api/system/metrics`), gọi `bank_get_answer_key`/đọc script Listening trước nộp, gọi `memory_write` ngoài `uc05_extractor` | `{}` |
| `403` | `INVALID_MEDIA_PATH` | Đường dẫn `/api/media/{kind}/{rel_path}` chứa traversal (`../`, `%2e%2e`) hoặc đuôi tệp ngoài whitelist (`.json`, ...) | `{}` |
| `404` | `NOT_FOUND` | Không tìm thấy `item_id`, `attempt_id`, `session_id`, `weakness_id`, `plan_id`, `run_id`, hoặc tệp media hợp lệ chưa tồn tại | `{}` |
| `409` | `CONFLICT` | Đã có phiên `in_progress` (`UC-01`/`UC-03`), `Approve` khi `overall_band is None`, thẩm định bài không ở `pending_review` (hoặc đã `rejected`), phát hành báo cáo khi `pending_attempt_ids` khác rỗng, `retry-scoring` bài không ở `failed`/`submitted` | `{}` |
| `422` | `SCORING_FAILED` | Chấm `UC-02`/`UC-03`/`UC-07` lỗi sau `2` retry hoặc `LLMTransportError` (đã lưu `attempts.status="failed"`) | `{"attempt_id": str}` |
| `422` | `GENERATION_FAILED` | Sinh đề `UC-04` thất bại sau `3` lượt (`1` gốc + `2` sinh lại) | `{}` |
| `502` | `TTS_UNAVAILABLE` | `tts_speak` lỗi mạng sau `2` retry vận chuyển (hủy phát hành đề Listening) | `{}` |

### B. Hợp đồng Request / Response Payload cho Các Endpoint Cốt lõi

* `POST /api/demo/select-account`: Req `{"user_id": str}` → `200` `{"user_id", "display_name", "role", "class_id", "allowed_class_ids", "last_login_at"}`.
* `GET /api/runs/{run_id}` → `200` `RunStatusResponse` (`{"run_id", "uc_type", "status", "steps": [{"step", "status", "latency_ms"?, "error_detail"?}], "termination_reason"}`).
* `GET /api/system/metrics` *(chỉ `teacher`)* → `200` `SystemMetricsResponse` (`{"tokens_by_uc", "tool_failure_rate", "avg_iterations_per_task", "avg_latency_ms_by_uc", "anomalous_termination_rate"}`).
* `GET /api/bank/items?skill=&question_type=&topic=&difficulty=&target_band=` → `200` `list[BankItemSummary]`; `GET /api/bank/items/{item_id}?attempt_id=` → `200` `BankItemDetail` (ẩn `answer_key`/script Listening trước nộp; mọi `audio_path` & `chart_image` tương đối từ `data/bank/`).
* `PUT /api/profile/goals`: Req `{"target_band": float, "exam_date": "YYYY-MM-DD", "weekly_hours_limit": float}` → `200` hồ sơ mục tiêu (kiểm tra `exam_date >= today_vn + 2 days`).
* `POST /api/placement/sessions`: Req `{}` → `201` `PlacementSessionDTO` (`session_id`, `status`, `current_phase`, `current_item`, `speaking_state`, `result`); `GET /api/placement/sessions/active` → `200` `PlacementSessionDTO | null`.
* `POST /api/placement/sessions/{id}/submit-step`: Req `{"confirmed": true, "answers"?: dict[str, str], "essay_text"?: str, "speaking_answer"?: str, "finish_speaking"?: bool}` → `200` `PlacementSessionDTO`.
* `POST /api/placement/sessions/{id}/skip-skill` & `.../cancel`: Req `{"confirmed": true}` → `200` `PlacementSessionDTO`.
* `POST /api/uc04/generate`: Req `{"skill": "reading"|"listening", "topic": str, "target_band": float}` → `201` `BankItemDetail` đã ẩn `answer_key` (và ẩn script nếu `listening`).
* `PUT /api/attempts/draft`: Req `{"item_id": str, "elapsed_seconds": int, "answers"?: dict[str, str], "essay_text"?: str}` → `200` `{"attempt_id", "status": "draft", "elapsed_seconds"}`.
* `GET /api/attempts?item_id=&status=` → `200` `list[AttemptSummary]`; `GET /api/attempts/{id}` → `200` `AttemptDetail` (chứa `submission: dict | None`, `assessment: dict | None`, `flags`, `pending_reasons`, `review_reason`, `elapsed_seconds`, `scored_at`).
* `POST /api/attempts/submit`: Req `{"item_id": str, "confirmed": true, "elapsed_seconds": int, "activity_id"?: str, "answers"?: dict[str, str], "essay_text"?: str, "grading_mode"?: "standard"|"council"}` → `200` `AttemptDetail`.
* `POST /api/attempts/{id}/retry-scoring`: Req `{}` → `200` `AttemptDetail` (hỗ trợ `uc02`, `uc03`, `uc07` ở `failed` hoặc `submitted`, reset `submitted_at` khi thành công).
* `POST /api/speaking/sessions`: Req `{"topic_id"?: str, "activity_id"?: str}` → `201` `SpeakingSessionDTO` (trả `SpeakingSessionState` + `prep_seconds_remaining: int | null` + `current_cue_card`); `GET /api/speaking/sessions/active` → `200` `SpeakingSessionDTO | null`.
* `POST /api/speaking/sessions/{id}/turn`: Req `{"message": str, "elapsed_seconds": int, "start_part2_early"?: bool}` → `200` `SpeakingSessionDTO` (+ `attempt` nếu `part == "completed"`).
* `POST /api/speaking/sessions/{id}/abandon`: Req `{"confirmed": true}` → `200` `SpeakingSessionDTO`.
* `PATCH /api/weaknesses/{id}`: Req `{"weakness": str}` (`1..200` ký tự) → `200` `LearnerWeaknessItem`.
* `DELETE /api/weaknesses/{id}`: Req `{"confirmed": true}` → `200` `{"deleted_weakness_id": str, "proposed_plan_id": str | null}`.
* `POST /api/study-plans/generate`: Req `{}` → `201` `StudyPlan` (`approval_status="pending_approval"`).
* `POST /api/study-plans/{id}/decision`: Req `{"decision": "approve"|"reject", "confirmed": true, "rejection_reason"?: str}` → `200` `StudyPlan`.
* `PATCH /api/study-plans/{id}/activities/{act_id}`: Req `{"completed": bool}` → `200` `StudyPlan`.
* `GET /api/reports/weekly?learner_id=&period_start=YYYY-MM-DD`: `200` `WeeklyProgressReport` (mặc định `learner_id = actor.user_id`, `period_start = Thứ Hai tuần hiện tại UTC+7`).
* `GET /api/teacher/review-queue` *(chỉ `teacher`)* → `200` `ReviewQueueResponse` (`{"pending_count": int, "items": list[AttemptSummary]}`).
* `POST /api/teacher/reviews/{attempt_id}`: Req `{"decision": "approve"|"override"|"reject", "confirmed": true, "reason"?: str, "criteria_overrides"?: dict[str, float]}` → `200` `AttemptDetail` (bắt buộc `reason` với `override`/`reject`; `criteria_overrides` đủ 4 tiêu chí với Writing, 3 tiêu chí với Speaking văn bản).
* `POST /api/assistant/chat`: Req `{"message": str}` → `200` `{"reply": str, "run_id": str, "tools_used": list[str]}`.

### C. Hợp đồng Interface cho Mock (`FakeLLMClient`) & `ToolGateway` Injection

* **`FakeLLMClient` (`backend/llm.py`):**
  * Khởi tạo: `FakeLLMClient(responses: dict[str, list[Any] | Callable] | None = None)`.
  * Mỗi lời gọi `generate_structured(call_key, ...)` pop tuần tự phần tử tiếp theo trong hàng đợi `responses[call_key]` dưới `threading.Lock` (an toàn cho `ThreadPoolExecutor` ở `UC-07`; nếu phần tử là `Exception` thì raise để test retry/`LLMTransportError`; nếu là `Callable` thì gọi `fn(call_key, system_prefix, user_content, response_schema)`). Lưu nhật ký `self.calls` cho test assert cách ly ngữ cảnh (`UC-07`) và số lần gọi (`0` lần cho nhánh tất định).
  * `embed_texts(texts)`: trả ma trận `numpy.ndarray` `float32` `shape == (len(texts), 768)` chuẩn hóa L2 từ băm word/char n-gram tất định.
  * `synthesize_speech(script_text, speakers, output_path)`: ghi tệp `.wav` im lặng hợp lệ (`24kHz`, 16-bit mono) bằng thư viện chuẩn `wave` (hỗ trợ ép ném lỗi để test `502 TTS_UNAVAILABLE`).
* **`ToolGateway` (`backend/harness.py`):**
  * `register(name: str, handler: Callable)` + `invoke(name: str, args: dict, actor: ActorContext, caller_workflow: str, tracer: RunTracer | None = None) -> ToolResult`.
  * Toàn bộ chốt chặn bảo mật/RBAC (`confirmed=True` cho `submit_section`/`memory_delete`, `caller_workflow == "uc05_extractor"` + `attempt_id` `scored` + `not is_deterministic_short` cho `memory_write`, `tts_speak` chỉ mở cho `caller_workflow in {"uc04_generator", "prepare_assets"}`, khóa `publish_report` khi còn `pending_attempt_ids`) thực thi **tập trung ở `ToolGateway`** (`T10a`). `T10a` đăng ký sẵn các công cụ DB/Bank/Calc và nhận đăng ký handler thật từ `T11` (`UC-05`) / `T16` (`UC-10`) tại `app.py` (không import vòng, không nhân đôi logic).

---

## GIAI ĐOẠN 1: NỀN TẢNG & RANH GIỚI TẤT ĐỊNH (`T01`–`T05`)

### `T01` — Khởi tạo dự án & Cấu hình (`backend/config.py`)
* **Phụ trách:** Nguyễn Nhật Thành | **Phụ thuộc:** —
* **Tệp tạo/sửa:** `pyproject.toml`, `.gitignore`, `backend/__init__.py`, `backend/config.py`, `tests/conftest.py`, `tests/unit/test_config.py`.
* **Yêu cầu kỹ thuật:**
  * Khai báo dependencies tối thiểu theo [plan.md](file:///d:/ILA/plan.md#L18) (`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy>=2.0`, `langgraph`, `langgraph-checkpoint-sqlite`, `google-genai>=2.25.0`, `numpy`, `pypdf`, `pytest`, `httpx`), đăng ký pytest marker `live_api`.
  * Cập nhật `.gitignore` đủ danh mục runtime/dữ liệu tạm ([plan.md](file:///d:/ILA/plan.md#L94)).
  * `Settings(BaseSettings)` chứa đủ 9 biến đang bật trong [.env.example](file:///d:/ILA/.env.example) (6 biến Gemini + `LLM_PROVIDER`, `EMBEDDING_PROVIDER`, `TTS_PROVIDER`; tùy chọn Groq để dạng chú thích), đường dẫn (`DATABASE_URL`, `CHECKPOINT_DB_PATH`, `KNOWLEDGE_INDEX_PATH`, `BANK_DIR`, `KNOWLEDGE_DIR`, `SEED_DIR`), ngưỡng nghiệp vụ, timeout (`LLM_TIMEOUT_SECONDS=45`, `TTS_TIMEOUT_SECONDS=120`), bảng giá USD/1M token, hằng số `DISCLAIMER_AI`/`DISCLAIMER_TEACHER` và bảng `TASK_ROUTING` (`16` `call_key` + tier + `temperature`, [plan.md](file:///d:/ILA/plan.md#L32-L49)).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_config.py` xanh — verify đủ `16` `call_key`, không hardcode API key, ghi đè env hoạt động.

### `T02` — Hợp đồng Dữ liệu & Request/Response Models (`backend/schemas.py`)
* **Phụ trách:** Trần Khôi Nguyên | **Phụ thuộc:** `T01`
* **Tệp tạo/sửa:** `backend/schemas.py`, `tests/contract/test_schemas.py`.
* **Yêu cầu kỹ thuật:**
  * Định nghĩa Pydantic v2 khớp `100%` `13` JSON Schemas của [spec.md](file:///d:/ILA/spec.md): `BankItemMetadata`, `PlacementResult`, `WritingAssessment`, `SpeakingSessionState`, `SpeakingAssessment`, `GeneratedPracticeSet`, `ReadingListeningAttempt`, `LearnerWeaknessItem`, `StudyPlan`, `CouncilAssessment`, `WeeklyProgressReport`, `ClassWeeklyReport`, `AuditLogEntry`.
  * Giữ gọn phần còn lại: `ToolResult`, `EscalationPayload`, Request models theo **Hợp đồng B** (`SubmitStepRequest`, `SubmitAttemptRequest`, `DraftAttemptRequest`, `TeacherReviewRequest`, ...), `AttemptSummary`, `AttemptDetail` (có `submission: dict[str, Any] | None` và **`assessment: dict[str, Any] | None`** để tránh `500 ResponseValidationError` khi ẩn trường `band` ở trạng thái `pending_review`), `5` shared Response DTOs (`RunStatusResponse`, `SystemMetricsResponse`, `ReviewQueueResponse`, `BankItemSummary`, `BankItemDetail`), và `ApiErrorResponse`. *(Không tạo lớp DTO chuyển đổi nội bộ cho cấu trúc bank — để dict/dataclass mỏng trong `knowledge.py`).*
  * Khóa ràng buộc ngữ nghĩa: `task1` dùng `Task Achievement`, `task2` dùng `Task Response`; bước điểm `0.5` trong `[0.0, 9.0]`; `completion` buộc `word_limit >= 1`; `bank_partition == "placement"` buộc có `difficulty`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/contract/test_schemas.py` xanh — phủ cả valid và invalid boundary cases cho đủ `13` schema + Request/Response models.

### `T03` — Bộ tính toán & Kiểm chứng Tất định (`backend/deterministic.py`)
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T02`
* **Tệp tạo/sửa:** `backend/deterministic.py`, `tests/fixtures/text_parity.json`, `tests/unit/test_deterministic.py`.
* **Yêu cầu kỹ thuật:**
  * Triển khai thuần hàm (`0` I/O, `0` LLM) đúng [spec.md](file:///d:/ILA/spec.md#L69-L96) và [plan.md](file:///d:/ILA/plan.md#L174-L185):
    * `canonicalize_text`, `count_words(text, speakers=None)`, `check_english_input` (`ascii_letters / unicode_letters >= 0.85`).
    * `round_ielts_half` & `compute_band` dùng `decimal.Decimal`.
    * `convert_rl_raw_to_band` (`0..40` Academic Reading & Listening), `grade_rl_answers` (chuẩn hóa dấu câu biên, `word_limit`, `allow_number`, nhóm `unordered_group_id` dùng tập `seen`/`remaining`).
    * `locate_and_verify_quote(canonical_text, quote, start_char=None, end_char=None, sentence_id=None)` (tự định vị code point Unicode, chỉ fail khi `quote` không tồn tại nguyên văn) và `build_sentence_index`.
    * `route_placement_cluster`, `compute_placement_skill_result` (`Anchor-Shift`, ưu tiên `low → high → medium`), `select_recommended_focus` (hòa: `writing > speaking > reading > listening`).
    * `validate_generated_item_layer1`, `validate_study_plan` (kể cả tuần lẻ `round(limit * d / 7, 2)` & `≥ 70%` Top-3 `active`), `compute_council_metrics`, `verify_report_numbers` (miễn trừ nhãn cố định như `"Task 1"`, `"Part 2"`).
  * Tạo `tests/fixtures/text_parity.json` (từ ghép gạch nối, viết tắt, số có dấu phẩy/`%`/`$`, `Speaker 1:`/`Dr Lewis:`, ký tự Unicode `—`, `“”`, emoji) dùng chung cho Python & TypeScript.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_deterministic.py` xanh `100%` — phủ biên làm tròn `0.249/0.25/0.749/0.75`, `0..40` R/L, `unordered_group_id` điền trùng, Unicode code-point slicing và `validate_study_plan` tuần lẻ.

### `T04` — Cơ sở dữ liệu SQLite WAL, Triggers, `SqliteSaver`, Seed & Retention (`backend/db.py`)
* **Phụ trách:** Trần Khôi Nguyên | **Phụ thuộc:** `T02`
* **Tệp tạo/sửa:** `backend/db.py`, `data/seed/demo_seed.json`, `tests/unit/test_db.py`.
* **Yêu cầu kỹ thuật:**
  * Cấu hình SQLAlchemy 2.0 trên `ila.db` đặt `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;` trên mọi kết nối; cung cấp `session_scope()` đảm bảo commit ngắn, không giữ write lock qua I/O.
  * Tạo đủ `11` bảng ORM ([plan.md](file:///d:/ILA/plan.md#L107-L119)) và `03` SQLite Triggers bất biến (`trg_audit_logs_no_update`, `trg_audit_logs_no_delete`, `trg_attempts_rejected_immutable`).
  * Cung cấp `create_uc10_checkpointer(checkpoint_db_path)` mở `SqliteSaver` trên tệp riêng `data/runtime/uc10_checkpoints.db` (`check_same_thread=False`, bật WAL + `busy_timeout=5000`, tránh xung đột lock với `ila.db`).
  * Tạo `data/seed/demo_seed.json` (`06` học viên `learner_a1..a3` lớp `CLASS-A`, `learner_b1..b3` lớp `CLASS-B`; `02` giáo viên `teacher_ha`→`CLASS-A`, `teacher_lan`→`CLASS-B`; gồm 1 bài `R001` đã `scored` cho `learner_a1`, 1 tuần đã đóng có bài `pending_review`, 1 tuần rỗng, điểm yếu & kế hoạch mẫu) và `seed_database(session, embedder=None)` (idempotent).
  * Triển khai `run_retention_cleanup(session, as_of_date)` (`F05.8`: xóa cứng `learner_weaknesses`, `rl_wrong_tally`, `study_plans` khi `max(last_login_at, last_attempt_submitted_at) ≤ as_of_date - 365 days`; giữ `attempts`, `weekly_reports`, `audit_logs`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_db.py` xanh — chứng minh `UPDATE`/`DELETE` trên `audit_logs` và `UPDATE` trên `attempts(status='rejected')` bị SQLite chặn lỗi; `seed_database` idempotent; `run_retention_cleanup` đúng ranh giới `364` vs `365` ngày.

### `T05` — Bảo mật, Phân quyền, Nonce-XML & Kiểm toán (`backend/security.py`)
* **Phụ trách:** Lê Thiện | **Phụ thuộc:** `T04`
* **Tệp tạo/sửa:** `backend/security.py`, `tests/unit/test_security.py`.
* **Yêu cầu kỹ thuật:**
  * `get_actor_context(user_id, db)`: đọc trực tiếp `users` + `teacher_classes` trả `ActorContext(user_id, role, class_id, allowed_class_ids)`.
  * Guard phân quyền (`assert_can_access_learner`, `assert_can_access_class`, `assert_teacher`) và `validate_media_path(kind, rel_path, bank_dir)` theo thứ tự cứng: `unquote → resolve → is_relative_to → whitelist (.wav/.mp3 | .png/.jpg/.jpeg/.webp)` trước khi kiểm tra tồn tại (`403 INVALID_MEDIA_PATH` traversal/`.json`, `404 NOT_FOUND` thiếu tệp media hợp lệ).
  * `wrap_untrusted(text)` bọc `<untrusted_input_{nonce}>...</untrusted_input_{nonce}>` (`12` hex ngẫu nhiên, giữ nguyên tuyệt đối nội dung); `validate_weakness_edit(text)` (`1..200` ký tự); `regex_injection_match(text)`.
  * `sanitize_trace_payload(obj)`: thay đệ quy khóa thuộc `FORBIDDEN_TRACE_KEYS` ([plan.md](file:///d:/ILA/plan.md#L191), **không** chặn `error_detail`/`message`) bằng `{char_len, word_count, sha256_12}` và che Email/SĐT bằng regex.
  * `record_audit_log(...)`: mở session SQLite độc lập, ghi đủ `5` action (`view_submission`, `access_denied`, `approve_score`, `override_score`, `reject_score`) và commit ngay.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_security.py` xanh — phủ traversal `../`, `%2e%2e`, `.json` block, Nonce-XML không đổi ký tự, sanitizer bảo toàn `error_detail` và ẩn bài làm/PII.

---

## GIAI ĐOẠN 2: TRI THỨC, LLM & HARNESS LÕI (`T06`–`T10b`)

### `T06` — Khách hàng Gemini, Embed 768, TTS & Mock (`backend/llm.py`)
* **Phụ trách:** Lê Thiện | **Phụ thuộc:** `T02`
* **Tệp tạo/sửa:** `backend/llm.py`, `tests/unit/test_llm.py`, `tests/integration/test_live_smoke.py`.
* **Yêu cầu kỹ thuật:**
  * Interface `LLMClientProtocol` + cài đặt `GeminiClient` (qua `google-genai>=2.25.0`) và `FakeLLMClient` (theo **Hợp đồng C**, offline `0` quota):
    * `generate_structured(call_key, system_prefix, user_content, response_schema, temperature=None)`: giữ `system_prefix` tĩnh ở đầu (Prompt Caching); timeout `45s`, exponential backoff `MAX_TRANSPORT_RETRIES = 2` cho `429`/`5xx`/timeout; hết retry ném `LLMTransportError`; trả `(parsed, TokenUsage, latency_ms)`.
    * `embed_texts(texts)`: gọi `embed_content(model=EMBEDDING_MODEL_ID, contents=texts, config=EmbedContentConfig(output_dimensionality=768))` (**không** truyền `task_type`), chuẩn hóa L2.
    * `synthesize_speech(script_text, speakers, output_path)`: dùng timeout riêng `TTS_TIMEOUT_SECONDS=120`; `1` giọng (`Kore`) hoặc `2` giọng (`MultiSpeakerVoiceConfig` `Kore`/`Charon`) cho script `≤ 350` từ; với `≥ 3` giọng **hoặc script `1–2` giọng dài `> 350` từ** (như `L001` Part 1/2/4 `795–1061` từ), tách theo lượt thoại/đoạn `≤ 350` từ (map 3 giọng `Charon`/`Kore`/`Puck`), tự phát hiện bỏ 44-byte RIFF header nếu có về raw PCM `24kHz` 16-bit mono, chèn `300ms` im lặng, ghi nguyên tử `.wav` qua `wave`.
  * Tạo sẵn `tests/integration/test_live_smoke.py` (`@pytest.mark.live_api`, ~20–30 dòng) kiểm 1 vòng gọi thật: `TIER_1` JSON, `TIER_2` kèm schema `WritingLLMOutput`, `embed_texts(768)`, `synthesize_speech` (1/2/3 giọng + 1 part dài `L001`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_llm.py` xanh (retry `429`→success, `LLMTransportError` sau `2` retry, ghép PCM cho cả 3 người nói lẫn script `> 350` từ tạo WAV đọc được bằng `wave.open`, vector L2 `shape == (n, 768)`, `FakeLLMClient` thread-safe). **Mốc kiểm chứng sớm:** khi `.env` có `GEMINI_API_KEY`, chạy ngay `pytest tests/integration/test_live_smoke.py -m live_api -v` trước khi sang P3.

### `T07` — Ngân hàng đề & Kho Tri thức (`backend/knowledge.py`)
* **Phụ trách:** Nguyễn Phước Thiện *(phối hợp Lê Thiện phần RAG/Plagiarism)* | **Phụ thuộc:** `T03`, `T05`, `T06`
* **Tệp tạo/sửa:** `backend/knowledge.py`, `tests/unit/test_knowledge.py`.
* **Yêu cầu kỹ thuật:**
  * `BankService`:
    * Startup Gate quét `BANK_DIR`, validate `BankItemMetadata` và kiểm tra đủ số lượng tối thiểu đúng [spec.md](file:///d:/ILA/spec.md#L138-L150) & [plan.md](file:///d:/ILA/plan.md#L131) (`Placement`: `≥ 2` cụm/mức `low`/`mid`/`high` R&L, `≥ 1` W, `≥ 1` S; `Practice`: `≥ 10` WT1, `≥ 10` WT2 đủ 5 dạng, `≥ 10` Speaking, `≥ 6` Reading `single_passage`, `≥ 1` Reading `full_test`, `≥ 4` Listening `single_part`, `≥ 1` Listening `full_test`).
    * Chuẩn hóa đa định dạng gọn nội bộ (`dict`/dataclass mỏng): R/L phân tầng (`R001`, `L001` gồm `4` `audio_path` theo từng part, `RP-*`, `PLC-R-*`, `PLC-L-*`) & phẳng (`GeneratedPracticeSet`), kế thừa `question > question_group`, `unordered_group_id`, `writing_task_1`/`writing_task1` kèm multi-CSV + `chart_image = null`, Speaking `PLC-S` vs `SPK`, mặc định `recommended_minutes`. Chuẩn hóa mọi `audio_path` và `chart_image` trả ra ở `BankItemDetail` thành đường dẫn **tương đối từ `data/bank/`** khớp trực tiếp `/api/media/{kind}/{rel_path}`.
    * Khóa 3 chiều: `search_items` (ẩn `placement`, `answer_key`, script Listening), `get_item` (ẩn `answer_key`; ẩn script Listening trừ khi có `attempt_id` đã nộp hợp lệ của chính chủ; `placement` chỉ mở đúng cụm đang active), `get_answer_key` (kiểm tra tồn tại + khớp `item_id` + quyền sở hữu + trạng thái `submitted`/`scored`, vi phạm trả `ACCESS_DENIED` + `record_audit_log`), và `register_generated_item` cập nhật ngay chỉ mục RAM.
  * `KnowledgeIndex`:
    * Nạp `120` Band Descriptors (`writing_task1`/`writing_task2`/`speaking`) — `retrieve_descriptors(test_part, criteria, include_vn_notes)` lọc cứng metadata trả **đủ `10` mức Band `0..9`**.
    * Nạp `vn_error_notes` (`vn_common_errors.jsonl`): luôn lọc cứng `skill in (target_skill, "both")` và trả thẳng danh mục gọn `{note_id, category, title, pattern_summary}` (không nhánh `> 25`, không nhúng `.npz`).
    * Quản lý `.npz` (`float32` chuẩn L2 + metadata `model_id`/`dim`, ghi nguyên tử `tmp.npz` → `os.replace` dưới `threading.Lock`) cho `plagiarism_corpus` và ngân hàng R/L.
    * `check_plagiarism(essay_text, threshold=0.80)`: `max(0.5*dense + 0.5*lexical, lexical)` với `lexical = max(4gram_containment, mean_top_sentence_jaccard)` trên CPU (`0` API call cấp câu), trả `{max_similarity, matched_corpus_id, matched_spans[]}`.
    * `check_bank_similarity(text, skill)`: `max(cosine_sim, word_5gram_containment)` so với đề cùng `skill` (`≤ 0.90`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_knowledge.py` xanh (chạy trên `tmp_path` đủ Startup Gate + từ chối mục thiếu `license`/`source` + khóa 3 chiều + lọc `vn_error_notes` cho `writing`/`speaking` + công thức `check_plagiarism` phân tách bài chép nguyên văn vs bài tự viết khác nội dung; lưu ý đánh giá Recall/FP trên `PLAG-06..10` đồng nghĩa thực hiện bằng embedding thật tại `T21`).

### `T08` — CLI Chuẩn bị Tài nguyên (`scripts/prepare_assets.py`)
* **Phụ trách:** Nguyễn Phước Thiện | **Phụ thuộc:** `T04`, `T07`
* **Tệp tạo/sửa:** `scripts/prepare_assets.py`, `data/knowledge/band_descriptors/*.jsonl`, `evals/datasets/placement_profiles.jsonl`, `tests/unit/test_prepare_assets.py`.
* **Yêu cầu kỹ thuật:**
  * Một CLI `argparse` thống nhất 5 cờ ([plan.md](file:///d:/ILA/plan.md#L162-L167)):
    * `--descriptors`: tải 2 PDF trong [band_descriptors.txt](file:///d:/ILA/band_descriptors.txt), trích xuất tất định thành đúng `120` bản ghi (`40` WT1 + `40` WT2 + `40` Speaking) kèm `descriptor_id`, `version`, `source_url` *(chạy thật ngay trong `T08`, kiểm mắt 3–4 đoạn mẫu để xác nhận không dính 4 cột bảng; nếu `pypdf` dính cột thì đổi ngay sang `pdfplumber` trong `pyproject.toml`)*.
    * `--index`: tạo `data/runtime/knowledge_index.npz` từ `plagiarism_corpus` và ngân hàng R/L hiện có; backfill `embedding_blob` cho seed weaknesses nếu rỗng.
    * `--audio`: quét `L001.json` (kể cả Part 3 3 vai nói), `data/bank/practice/listening/parts/*.json` và `data/bank/placement/listening/*.json`, chỉ sinh các tệp `.wav` còn thiếu qua `llm.synthesize_speech`.
    * `--placement-profiles`: sinh `evals/datasets/placement_profiles.jsonl` (`12` hồ sơ Band `4.0–8.0` phủ `EC-01.1..01.5`) bằng cách ghép kịch bản đúng/sai R/L tất định với bài mẫu Writing/Speaking có điểm chuẩn lấy trực tiếp từ `writing_benchmark.jsonl` và `speaking_benchmark.jsonl` (cấm dùng LLM tự gán điểm chuẩn).
    * `--retention-as-of YYYY-MM-DD`: chạy `db.run_retention_cleanup` in tóm tắt số bản ghi đã xóa.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_prepare_assets.py` xanh (chạy offline với `FakeLLMClient` và fixture PDF/text mẫu trên `tmp_path`); chạy thành công `--descriptors` (đủ đúng `120` đoạn) và `--placement-profiles` (`12` hồ sơ hợp lệ, `0%` giao `skills/*/examples/`).

### `T09` — 04 Kỹ năng Tái sử dụng (`skills/`)
* **Phụ trách:** Hồ Văn Thành *(phối hợp Nguyễn Phước Thiện: `reading-item-generation`/`speaking-examiner`, Lê Thiện: `writing-assessment`, Trần Khôi Nguyên: `study-plan`)* | **Phụ thuộc:** `T01`
* **Tệp tạo/sửa:** `skills/{writing-assessment,reading-item-generation,speaking-examiner,study-plan}/{SKILL.md,references/*,examples/*}`, `tests/contract/test_skills.py`.
* **Yêu cầu kỹ thuật:**
  * Đủ `04` kỹ năng chuẩn `P1` ([spec.md](file:///d:/ILA/spec.md#L218-L227)): viết hoàn toàn bằng **tiếng Anh**.
  * Frontmatter YAML có `name`, `description` (chỉ rõ *When to trigger* & *When NOT to trigger*), `allowed-tools`.
  * Body `5–8` bước bắt đầu bằng động từ hành động, áp dụng Progressive Disclosure trỏ sang `references/` và kết thúc bằng bước `Final Check`; không chứa lệnh shell tùy ý.
  * `examples/` tự biên soạn ngắn gọn, kiểm định `0%` trùng lặp với toàn bộ `evals/datasets/*`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/contract/test_skills.py` xanh — kiểm tra YAML frontmatter, số bước `5–8`, có `Final Check`, và `0%` overlap văn bản với `evals/datasets/`.

### `T10a` — Lõi Harness (`backend/harness.py` — Phần 1: Gateway, Tracer & Verifiers)
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T05`, `T07`, `T09`
* **Tệp tạo/sửa:** `backend/harness.py`, `tests/contract/test_tool_gateway.py`, `tests/unit/test_harness.py`.
* **Yêu cầu kỹ thuật:**
  * `ToolGateway` (theo **Hợp đồng C**): đăng ký & cưỡng chế RBAC/khóa nghiệp vụ cho đủ `15` công cụ `P1` ([plan.md](file:///d:/ILA/plan.md#L206-L209)), trả phong bì `ToolResult`; cài sẵn các tool DB/Bank/Calc (`retrieve_descriptors`, `check_plagiarism`, `bank_*`, `count_words`, `compute_band`, `save_attempt`, `submit_section`, `tts_speak`) và nhận đăng ký handler từ `T11`/`T16` (`memory_*`, `query_progress_report`, `publish_report`) qua `register()`.
  * `LoopDetector(window_size=6, max_repeats=2, max_stall=4)`.
  * `RunTracer` (RAM-first + 1 DB write): cập nhật bước đã qua `sanitize_trace_payload` vào `active_runs: dict` trên RAM dưới `threading.Lock` cho `GET /api/runs/{run_id}` poll tức thời, và ghi `execution_traces` vào `ila.db` **1 lần duy nhất khi kết thúc run** kèm tổng hợp `5` KPI (`spec.md` §2.6.3).
  * `BoundedSelfCorrection`: tối đa `2` lần tự sửa kèm danh sách lỗi từ deterministic verifier; tách biệt `LLMTransportError`.
  * `SkillRegistry` (nạp frontmatter lúc khởi động, nạp full body + `references/`/`examples/` khi chạy UC) & `ContextBuilder` (tiền tố tĩnh Prompt Caching + `<sentence_index>` + `<reference_data_tables>` + `Nonce-XML`).
  * `AttemptService`: đánh giá `3` điều kiện `pending_review`; `redact_attempt_for_actor` (với `UC-07` `pending_review`, ẩn mọi trường điểm & `arbitration_metrics`, **giữ** `comment`, `evidence`, `corrections` trong `examiner_a`/`examiner_b`); dựng `EscalationPayload` 3 phần (khóa `Approve` khi `overall_band is None`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/contract/test_tool_gateway.py tests/unit/test_harness.py` xanh — chứng minh chặn `memory_write` ngoài `uc05_extractor`, chặn `tts_speak` từ LLM, `submit_section`/`memory_delete` đòi `confirmed=True`, `LoopDetector` dừng ở lần lặp thứ 3, `RunTracer` đọc RAM khi đang chạy & ghi 1 lần khi xong, redact `UC-07` còn `comment`/`corrections`.

### `T10b` — Trợ lý Hội thoại `AssistantAgent` (`backend/harness.py` — Phần 2)
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T10a`
* **Tệp tạo/sửa:** `backend/harness.py`, `tests/unit/test_assistant_agent.py`.
* **Yêu cầu kỹ thuật:**
  * `AssistantAgent`: vòng ReAct tối đa `5` bước (`call_key="assistant_chat"`), chỉ cấp `4` tool đọc (`bank_search`, `bank_get_item`, `memory_read`, `query_progress_report`).
  * Prompt buộc gọi tool kiểm quyền; bổ sung kiểm tra dự phòng ghi `audit_logs(action="access_denied")` nếu câu hỏi đề cập `learner_id`/`class_id`/tên lớp ngoài `actor.allowed_class_ids` mà LLM tự từ chối không gọi tool.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_assistant_agent.py` xanh — chứng minh dừng cứng ở `5` bước, không thể gọi `memory_write`/`bank_get_answer_key`/`tts_speak`, và cả 2 nhánh (gọi tool bị chặn + LLM tự từ chối) đều ghi `audit_logs(action="access_denied")`.

---

## GIAI ĐOẠN 3: 07 USE CASES & REST API (`T11`–`T17`)

### `T11` — `UC-05` Bộ nhớ Điểm yếu & Kế hoạch Học (`backend/uc05_memory_plan.py`)
* **Phụ trách:** Trần Khôi Nguyên | **Phụ thuộc:** `T10a`
* **Tệp tạo/sửa:** `backend/uc05_memory_plan.py`, `tests/integration/test_uc05_memory_plan.py`.
* **Yêu cầu kỹ thuật:**
  * `extract_and_update_weaknesses`: chỉ nhận `status == "scored"` và `not is_deterministic_short`; phân nhóm theo `scope_key` ([plan.md](file:///d:/ILA/plan.md#L275)); cung cấp handler đăng ký vào `ToolGateway` cho `memory_read`, `memory_write`, `memory_delete`.
  * Nhánh Writing/Speaking: truyền điểm yếu hiện có cùng `scope_key` vào prompt `uc05_extract_weaknesses` để tái sử dụng `weakness_id`, kết hợp chốt chặn Cosine `≥ 0.82`; cập nhật `count` (`+1`/bài), `clean_streak` (`1 → improving`, `≥ 2 → resolved` chỉ trên bài `uc_type != "uc01"`).
  * Nhánh R/L (`0` LLM): `rl_wrong_tally` cộng dồn `≥ 2` câu sai `consumed=False` mới tạo bản ghi (`quote` định dạng `"Q{num}: {prompt} | Ans: {ans} | Key: {key}"`); khi đã có điểm yếu thì `< 80%` tái phạm / `≥ 80%` tăng `clean_streak`.
  * CRUD điểm yếu: `PATCH` (`1..200` ký tự, tính lại `embedding_blob`, kiểm tra RBAC chính chủ); `DELETE` (`confirmed=True`, kiểm tra RBAC chính chủ, xóa cứng + gỡ tham chiếu trên kế hoạch `approved`/`pending_approval` + tự đề xuất plan mới nếu đang được tham chiếu).
  * `StudyPlan`: kiểm tra `exam_date ≥ today_vn + 2 days`; tính tất định `current_overall_band`, `required_hours`, `available_hours`, `feasibility_warning`; gọi `uc05_generate_plan` (`study-plan` skill) + `validate_study_plan` (`BoundedSelfCorrection <= 2`) + fallback phân bổ Python tất định (~20 dòng chia `≥ 70%` giờ vào Top-3 `active`); vòng đời `pending_approval → approved / rejected / superseded`; cập nhật `activities[].completed` **cả hai đường**: tự động khi nộp bài có `activity_id` và thủ công (`toggle_activity_completed`, [spec.md](file:///d:/ILA/spec.md#L973)).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc05_memory_plan.py` xanh — phủ `EC-05.1..05.5`, `F05.8`, RBAC chặn sửa/xóa điểm yếu người khác, `toggle_activity_completed`, `rl_wrong_tally` không hồi sinh mục đã xóa, và `0%` trùng lặp bộ nhớ.

### `T12` — `UC-02` Chấm Writing Chuẩn & Hậu kiểm Dùng chung (`backend/uc02_writing.py`)
* **Phụ trách:** Lê Thiện | **Phụ thuộc:** `T11`
* **Tệp tạo/sửa:** `backend/uc02_writing.py`, `tests/integration/test_uc02_writing.py`.
* **Yêu cầu kỹ thuật:**
  * Tách `grade_writing_single(...)` và `verify_writing_assessment(...)` để `UC-07` tái sử dụng trực tiếp.
  * Đủ luồng [plan.md](file:///d:/ILA/plan.md#L238-L245): `canonicalize_text` → `check_english_input` → nhánh `1..20` từ Band `1.0` tất định (`0` LLM, miễn plagiarism/pending/`UC-05`) → nhánh `> 20` từ (`under_length` theo `item.min_words`, `check_plagiarism`, nạp trọn `40` descriptors `0..9` + `vn_error_notes` lọc theo `writing` + CSV Task 1 + `<sentence_index>` + `Nonce-XML`).
  * Hậu kiểm tất định: đủ 4 tiêu chí đúng `task_type`, `locate_and_verify_quote`, `100%` `descriptor_refs` & `note_ref` hợp lệ, hợp nhất `injection_detected` (`regex OR LLM`), áp trần `TA/TR ≤ 5.0` khi `off_topic`, tính `overall_band = compute_band(...)`; `BoundedSelfCorrection <= 2`.
  * Quá retry hoặc `LLMTransportError`: lưu `attempts(status="failed")` giữ nguyên `essay_text` để chấm lại (`retry_writing_scoring` hỗ trợ `failed`/`submitted` và reset `submitted_at` khi thành công); thành công gọi `AttemptService` và `UC-05` (nếu `scored`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc02_writing.py` xanh — phủ `EC-02.1..02.6`, `SEC-01`, `SEC-03`, `SEC-04`, bài `≤ 20` từ (`0` LLM call), và luồng `failed → retry-scoring`. **Mốc kiểm chứng sớm:** khi `.env` có `GEMINI_API_KEY`, chạy spot-check live `5–6` bài trong `writing_benchmark.jsonl` (`@pytest.mark.live_api`) để kiểm hiệu chỉnh prompt và độ lệch `±0.5`/`±1.0` trước `T13`/`T21`.

### `T13` — `UC-07` Hội đồng Hai Giám khảo & Moderator (`backend/uc07_council.py`)
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T12`
* **Tệp tạo/sửa:** `backend/uc07_council.py`, `tests/integration/test_uc07_council.py`.
* **Yêu cầu kỹ thuật:**
  * Điều phối bằng Python tường minh + `ThreadPoolExecutor(max_workers=2)` (không dùng LangGraph).
  * Tiền xử lý `1` lần (`1..20` từ trả ngay đồng thuận Band `1.0` với `examiner_a = examiner_b = null`; `check_plagiarism` dùng chung).
  * Hai nhánh chạy song song cách ly tuyệt đối (chỉ đọc, không thấy bài chấm nhau): Giám khảo A (*Holistic*, `temp=0.0`) và Giám khảo B (*Analytic*, `temp=0.2`), mỗi bên dùng `grade_writing_single` + tự sửa `≤ 2` lần.
  * Định tuyến `if/else` tất định ([plan.md](file:///d:/ILA/plan.md#L296-L303)): `LLMTransportError` → lưu `failed` (hỗ trợ `retry-scoring` reset `submitted_at`); lỗi cấu trúc/trích dẫn 1 hoặc 2 bên → `escalated_to_teacher (examiner_failure)`; đồng thuận (`overall_delta ≤ 0.5`, `max_criterion_delta < 1.0`, không xung đột `off_topic`) → chốt trung bình không gọi Moderator; ngược lại gọi `uc07_moderator` (kiểm chứng `cited_quotes`, biên `[min, max]` trừ khi có `out_of_range_justification`, cưỡng chế `escalated_to_teacher` khi xung đột `off_topic` hoặc lỗi sau `2` retry).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc07_council.py` xanh — phủ `EC-07.1..07.5`, chứng minh `FakeLLMClient.calls` cách ly ngữ cảnh & chỉ đọc, `0%` gọi Moderator khi đồng thuận, `100%` gọi khi vượt ngưỡng, và luồng `LLMTransportError → failed → retry-scoring`.

### `T14` — `UC-01` Kiểm tra Đầu vào Thích ứng (`backend/uc01_placement.py`)
* **Phụ trách:** Nguyễn Nhật Thành | **Phụ thuộc:** `T11`
* **Tệp tạo/sửa:** `backend/uc01_placement.py`, `tests/integration/test_uc01_placement.py`.
* **Yêu cầu kỹ thuật:**
  * Python FSM trên `placement_sessions` (`reading → listening → writing → speaking → completed | cancelled`), tối đa `01` phiên `in_progress`/learner.
  * R/L: nạp cụm `mid` từ `PlacementBank` (không lặp `used_cluster_ids`), `submit-step(confirmed=True)` chấm tất định, định tuyến `Anchor-Shift`, dừng sớm sau cụm 2 khi ổn định `mid` hoặc dừng cứng cụm 3 (`items_answered ≤ 30`).
  * Writing (`PLC-W-*`, `min_words = 100`, gắn `under_length` khi `< 100`, `1..20` từ → Band `1.0`, không plagiarism/pending, nạp descriptors `writing_task2`, kiểm chứng trích dẫn & trần `TR ≤ 5.0` khi `off_topic`).
  * Speaking (`PLC-S-*`, `6` câu, chốt sớm `≥ 4`, nhắc tiếng Anh `≤ 2` lần/câu, lần 3 bỏ qua; nếu hết `6` câu mà số câu hợp lệ `< 4` → `assessed=False`, `band_estimate=None`, `confidence="low"`, `overall_estimate=None`, không gọi LLM).
  * `skip-skill`/`cancel` buộc `confirmed=True`; bỏ cả 4 → `cancelled`; hoàn tất (`≥ 1` kỹ năng) xác thực Schema `PlacementResult` (`≤ 2` retry nếu phần tổng hợp lỗi), lưu mỗi kỹ năng đạt thành `01` bản ghi `attempts(uc_type="uc01", status="scored", item_id=f"{session_id}:{skill}", question_type="placement_cluster" cho R/L)` kích hoạt `UC-05` & đề xuất `StudyPlan` (lỗi sinh plan không hỏng `UC-01`; `uc01` không tính vào thống kê `UC-10` hay `clean_streak` `UC-05`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc01_placement.py` xanh — phủ `EC-01.1..01.5`, khôi phục phiên dở, bỏ 4 kỹ năng, Speaking `< 4` câu hợp lệ, và verify bản ghi `attempts(uc_type="uc01")` đúng chuẩn.

### `T15a` — `UC-03` Speaking Mock 3 phần & Chấm Transcript (`backend/uc03_speaking.py`)
* **Phụ trách:** Nguyễn Phước Thiện | **Phụ thuộc:** `T11`
* **Tệp tạo/sửa:** `backend/uc03_speaking.py`, `tests/integration/test_uc03_speaking.py`.
* **Yêu cầu kỹ thuật:**
  * Lưu bền vững `SpeakingSessionState` (`part1 → part2 → part3 → completed | abandoned`, tối đa `01` phiên mở/learner), tính `prep_seconds_remaining` (`60s` Part 2, hỗ trợ `start_part2_early`).
  * Tách `substantive` (`P1 ≤ 8`, `P2 ≤ 2`, `P3 ≤ 8`, tổng `≤ 18`; **tối đa `01` câu gợi mở/câu hỏi chính**) và `procedural` (`≤ 2` liên tiếp/câu, `≤ 8`/phiên → `abandoned`).
  * Part 3 sinh `≥ 2` câu đào sâu từ `candidate_points` (khi `len ≥ 2`), chống lặp Cosine `< 0.82` (miễn gợi mở/nhắc lại).
  * Chấm transcript `TIER_2` + `30` descriptors `0..9` + `vn_error_notes` lọc `speaking`; hậu kiểm `quote in transcript[turn_index]` đúng `candidate`, `short_responses` tất định (`≥ 50%`), khóa cứng `Pronunciation = not_assessed (band=null)`, `overall_band = compute_band([FC, LR, GRA])`; lỗi lưu `attempts(status="failed")` bảo toàn `transcript` và hỗ trợ `retry-scoring` reset `submitted_at`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc03_speaking.py` xanh — phủ `EC-03.1..03.5`, `SEC-05`, trần `01` gợi mở/câu, bỏ dở chạm trần `08` `procedural`, và luồng `failed → retry-scoring`.

### `T15b` — `UC-04` Sinh đề R/L 2 lớp + TTS & Luyện tập (`backend/uc04_reading_listening.py`)
* **Phụ trách:** Nguyễn Phước Thiện | **Phụ thuộc:** `T11`
* **Tệp tạo/sửa:** `backend/uc04_reading_listening.py`, `tests/integration/test_uc04_rl.py`.
* **Yêu cầu kỹ thuật:**
  * Luồng A (`for attempt_idx in range(3)`): kiểm duyệt chủ đề (`uc04_topic_safety` trả `400 TOPIC_REJECTED` + `03` chủ đề thay thế) → sinh đề (`uc04_generate_item`, `reading-item-generation`) → Lớp 1 (`validate_generated_item_layer1`) → Lớp 2 (`uc04_blind_solver`, `TIER_2`) → lọc lỗi nếu `invalid_rate ≤ 0.20` và còn đủ câu/dạng → chống trùng kho `≤ 0.90` → `tts_speak` (Listening: lưu file tại `data/bank/practice/listening/parts/audio/GEN-{id}.wav` và ghi `content.audio_path = "practice/listening/parts/audio/GEN-{id}.wav"` tương đối từ `data/bank/`; lỗi sau `2` retry hủy phát hành `502 TTS_UNAVAILABLE`, tuyệt đối không lưu JSON thiếu `audio_path`) → lưu `GEN-*.json` + đăng ký RAM & `.npz`.
  * Luồng B: lưu nháp `draft`, nộp `confirmed=True` mở khóa `bank_get_answer_key`, chấm tất định (`full_test` quy đổi `band` + `DISCLAIMER_AI`; bài lẻ `band=null`), mở script Listening sau nộp, gọi `UC-05`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc04_rl.py` xanh — phủ `EC-04.1..04.5`, `SEC-02`, lọc câu lỗi `≤ 20%`, quá 3 lượt trả `422 GENERATION_FAILED`, và hủy phát hành khi TTS lỗi `502 TTS_UNAVAILABLE`.

### `T16` — `UC-10` Báo cáo Tuần (`LangGraph` + `SqliteSaver`) & Giáo viên Duyệt điểm (`backend/uc10_report_review.py`)
* **Phụ trách:** Lê Thiện | **Phụ thuộc:** `T11`
* **Tệp tạo/sửa:** `backend/uc10_report_review.py`, `tests/integration/test_uc10_report_review.py`.
* **Yêu cầu kỹ thuật:**
  * Múi giờ chuẩn `Asia/Ho_Chi_Minh` (`Thứ Hai 00:00:00 → Chủ Nhật 23:59:59`); cung cấp handler đăng ký vào `ToolGateway` cho `query_progress_report` và `publish_report`.
  * Tuần hiện tại (`period_end >= today_vn`): tính trực tiếp bản `preview` không lưu chốt, vẫn liệt kê `pending_attempt_ids` và **ẩn toàn bộ điểm Band của các bài `pending_review`** ([spec.md](file:///d:/ILA/spec.md#L1265)).
  * Tuần đã đóng (`period_end < today_vn`): `LangGraph` `StateGraph` + `SqliteSaver` (`uc10_checkpoints.db`, `thread_id = f"uc10:{learner_id}:{period_start}"`):
    * Node 1 `aggregate_initial_stats`: tính tất định + **idempotent `UPSERT`** vào `weekly_reports`.
    * Conditional Edge → Node 2 `await_teacher_reviews` (`interrupt({"pending_attempt_ids": ...})`) khi còn bài chờ duyệt; ẩn `recorded_scores = []`, `next_week_recommendations = []` khi `learner` xem bản `awaiting_teacher_review`.
    * Node 3 `finalize_and_publish`: áp biến thiên quyết định duyệt lên state → `verify_report_numbers` đối chiếu `100%` SQLite → tuần rỗng (`0` bài) không gọi LLM, ngược lại gọi `uc10_recommendations` kiểm chứng số → `publish_report` (`published`).
  * Xử lý thẩm định Giáo viên (`Approve` khóa cứng `409 CONFLICT` khi `band is None` / `Override` sửa từng tiêu chí + `compute_band` + `reason` / `Reject` bất biến + `reason`): cập nhật `score_source = "teacher_verified"` và **`assessment_json.disclaimer = DISCLAIMER_TEACHER`** khi `Approve`/`Override`, ghi `record_audit_log`, gọi `UC-05`, và **chỉ** gọi `graph.invoke(Command(resume=...))` khi bản ghi `weekly_reports` của kỳ tuần đó **đã tồn tại ở trạng thái `awaiting_teacher_review`** và đã hết `pending_review`.
  * `ClassWeeklyReport`: truy vấn trực tiếp cho `class_id ∈ allowed_class_ids`, gom cụm `common_weaknesses` Cosine `≥ 0.82` trong từng `skill` (Top `5`).
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/integration/test_uc10_report_review.py` xanh — phủ `EC-10.1..10.5`, bản `preview` ẩn điểm bài `pending_review`, ranh giới tuần UTC+7, trường hợp giáo viên duyệt bài **trước** khi báo cáo tuần được mở, `disclaimer` chuyển sang `DISCLAIMER_TEACHER`, và chứng minh Node 1 không chạy lại khi resume.

### `T17` — FastAPI Host, REST Routes, `security_redteam.jsonl` & Kiểm thử An toàn (`backend/app.py`)
* **Phụ trách:** Nguyễn Nhật Thành | **Phụ thuộc:** `T10b`, `T12`, `T13`, `T14`, `T15a`, `T15b`, `T16`
* **Tệp tạo/sửa:** `backend/app.py`, `evals/datasets/security_redteam.jsonl`, `tests/contract/test_api_routes.py`, `tests/integration/test_security_redteam.py`.
* **Yêu cầu kỹ thuật:**
  * FastAPI `lifespan`: chạy Startup Gate `BankService`, nạp `KnowledgeIndex`, `seed_database`, `run_retention_cleanup`, khởi tạo `SqliteSaver(uc10_checkpoints.db)`, bind handler `T11`/`T16` vào `ToolGateway`, cấu hình CORS.
  * **Quy tắc đồng bộ bắt buộc:** Mọi route gọi LLM hoặc SQLite đồng bộ **khai báo bằng `def`** (chạy trên threadpool, cấm `async def`) để không bao giờ block `GET /api/runs/{run_id}`.
  * Khai báo đủ toàn bộ endpoint theo **Hợp đồng A & B** (gồm `GET /api/placement/sessions/active`, `GET /api/speaking/sessions/active`, `GET /api/attempts?item_id=&status=`, và `5` shared Response DTOs từ `T02`) + `RequestValidationError` / domain error handlers thống nhất `{error_code, message_vi, details}`.
  * Tạo sạch `evals/datasets/security_redteam.jsonl` (`SEC-01..SEC-07` khớp bộ tài khoản `demo_seed.json`) và viết `tests/integration/test_security_redteam.py` thực thi trọn bộ **`SEC-01..SEC-07`** qua HTTP `TestClient`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest -m "not live_api"` toàn bộ backend (`unit` + `contract` + `integration` `EC-*` + `SEC-01..07` + RBAC `/api/runs/{id}`, `/api/system/metrics`, `/api/media/*` `403`/`404`) đạt `100%` xanh.

---

## GIAI ĐOẠN 4: GIAO DIỆN WEB & PARITY (`T18`–`T19f`)

### `T18` — Khung Frontend SPA, Parity TS, `api.ts` & Shared Components
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T02`, `T03`
* **Tệp tạo/sửa:** `frontend/{package.json,tsconfig.json,vite.config.ts,tailwind.config.js,index.html}`, `frontend/src/{main.tsx,App.tsx,api.ts,textParity.ts,components.tsx}`, `frontend/src/textParity.test.ts`, `frontend/src/components.test.tsx`.
* **Yêu cầu kỹ thuật:**
  * React `18` + TypeScript + Vite + Tailwind + Vitest (không Redux/Zustand/React Query).
  * `textParity.ts`: `canonicalizeText`, `countWords` (khớp `100%` `tests/fixtures/text_parity.json` với Python), `sliceUnicode(text, start, end)` dùng `Array.from`.
  * `api.ts`: client gọn nhẹ tự gắn `X-Demo-User`, sinh `X-Run-Id` và ánh xạ chuẩn lỗi **Hợp đồng A** `{error_code, message_vi, details}`.
  * `components.tsx`: đủ `09` shared components tiếng Việt ([plan.md](file:///d:/ILA/plan.md#L341-L347)): `TopBar`, `ScoreBadge` (gắn `DISCLAIMER_AI`/`DISCLAIMER_TEACHER`; ẩn `100%` điểm & `arbitration_metrics` khi `pending_review`), `EssaySpanHighlighter`, `TimerBar` (đếm ngược tham khảo, `Tạm dừng` + lưu nháp), `ConfirmModal`, `AudioPlayer`, `DataTableViewer`, `AgentProgressStepper` (poll `/api/runs/{id}` mỗi `800ms`), `AssistantPanel`.
* **Tiêu chí hoàn thành (`DoD`):** `cd frontend; npx vitest run` xanh — `100%` parity với `tests/fixtures/text_parity.json` và `ScoreBadge` ẩn hoàn toàn Band & `arbitration_metrics` khi `pending_review`.

### `T19a` — Trang `PlacementPage.tsx` (`UC-01`)
* **Phụ trách:** Nguyễn Nhật Thành | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/PlacementPage.tsx`.
* **Yêu cầu kỹ thuật:** Luồng 4 kỹ năng `UC-01`, đồng hồ đếm tiến, `Tiếp tục` / `Bỏ qua` / `Hủy & Làm lại` qua `ConfirmModal`, hiển thị `PlacementResult` kèm `recommended_focus` và `disclaimer`.
* **Tiêu chí hoàn thành (`DoD`):** `npx tsc --noEmit` xanh; luồng hoàn tất & bỏ qua kỹ năng hoạt động khớp API `UC-01`.

### `T19b` — Trang `ReadingListeningPage.tsx` (`UC-04`)
* **Phụ trách:** Nguyễn Phước Thiện | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/ReadingListeningPage.tsx`.
* **Yêu cầu kỹ thuật:** Tab sinh đề `UC-04` (hiển thị `03` chủ đề thay thế khi `TOPIC_REJECTED`) + tab làm bài lẻ/`full_test` từ `PracticeBank`, `TimerBar`, `AudioPlayer` (ẩn script Listening trước nộp, mở sau nộp kèm giải thích và `evidence_span`).
* **Tiêu chí hoàn thành (`DoD`):** `npx tsc --noEmit` xanh; ẩn hoàn toàn script/đáp án trước `submit_section`.

### `T19c` — Trang `WritingPage.tsx` (`UC-02`, `UC-07`)
* **Phụ trách:** Hồ Văn Thành | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/WritingPage.tsx`.
* **Yêu cầu kỹ thuật:** Chọn chế độ *"Chấm tiêu chuẩn"* (`UC-02`) vs *"Chấm Hội đồng"* (`UC-07`), bộ đếm từ trực tiếp (`textParity.ts`), `DataTableViewer` CSV + `chart.png`, `EssaySpanHighlighter`, bảng so sánh A / B / Moderator (ẩn điểm khi `pending_review`), nút *"Thử chấm lại"* khi `422 SCORING_FAILED`.
* **Tiêu chí hoàn thành (`DoD`):** `npx tsc --noEmit` xanh; highlight Unicode span và retry-scoring hoạt động đúng **Hợp đồng A & B**.

### `T19d` — Trang `SpeakingPage.tsx` (`UC-03`)
* **Phụ trách:** Nguyễn Phước Thiện | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/SpeakingPage.tsx`.
* **Yêu cầu kỹ thuật:** Phiên 3 phần `UC-03`, Cue Card Part 2 + đếm ngược `60s` (`prep_seconds_remaining`, cho phép bấm bắt đầu nói sớm), nút `Hủy & Làm lại` qua `ConfirmModal`, hiển thị `Pronunciation = not_assessed` và nút *"Thử chấm lại"* khi `422 SCORING_FAILED`.
* **Tiêu chí hoàn thành (`DoD`):** `npx tsc --noEmit` xanh; reload không mất `prep_seconds_remaining` và trạng thái phần thi.

### `T19e` — Trang `PlanProgressPage.tsx` (`UC-05`, `UC-10`)
* **Phụ trách:** Trần Khôi Nguyên | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/PlanProgressPage.tsx`.
* **Yêu cầu kỹ thuật:** Cấu hình mục tiêu (`target_band`, `exam_date`, `weekly_hours_limit`), CRUD điểm yếu (`ConfirmModal` khi xóa), duyệt/từ chối `StudyPlan`, checkbox đánh dấu/bỏ đánh dấu hoàn thành thủ công (`PATCH /api/study-plans/{id}/activities/{act_id}`), nút *"Làm ngay"* truyền `activity_id` sang trang luyện tập tương ứng, báo cáo tuần `UC-10` & lịch sử bài làm.
* **Tiêu chí hoàn thành (`DoD`):** `npx tsc --noEmit` xanh; đầy đủ vòng đời duyệt kế hoạch, manual toggle `completed` và hiển thị báo cáo `preview`/`awaiting_teacher_review`/`published`.

### `T19f` — Trang `TeacherPage.tsx` (`UC-10`, Metrics)
* **Phụ trách:** Lê Thiện | **Phụ thuộc:** `T17`, `T18`
* **Tệp tạo/sửa:** `frontend/src/TeacherPage.tsx`, `frontend/src/TeacherPage.test.tsx`.
* **Yêu cầu kỹ thuật:** Hàng đợi thẩm định `UC-10` (hiển thị gói bàn giao 3 phần, **khóa cứng nút `Approve` khi `band === null`**, form `Override` từng tiêu chí kèm `reason` bắt buộc, `Reject` kèm `reason` qua `ConfirmModal`), báo cáo tổng hợp lớp & bảng `5` chỉ số quan sát hệ thống.
* **Tiêu chí hoàn thành (`DoD`):** `cd frontend; npx tsc --noEmit; npx vitest run; npm run build` xanh `100%` (bao gồm `TeacherPage.test.tsx` xác minh khóa cứng `Approve` khi `band === null`).

---

## GIAI ĐOẠN 5: ĐÁNH GIÁ HỒI QUY, LIVE SMOKE & BÀN GIAO (`T20`–`T21`)

### `T20` — Hệ thống Đánh giá Tự động & Hồi quy (`evals/`)
* **Phụ trách:** Nguyễn Nhật Thành | **Phụ thuộc:** `T08`, `T17`
* **Tệp tạo/sửa:** `evals/__init__.py`, `evals/metrics.py`, `evals/run_all.py`, `tests/unit/test_evals.py`.
* **Yêu cầu kỹ thuật:**
  * `evals/metrics.py`: tính đủ bộ chỉ số bắt buộc [spec.md](file:///d:/ILA/spec.md#L1502-L1513) (`±1.0` `UC-01`, **MAE**, `±0.5`/`±1.0`, **QWK**, `100%` quote/ref, P/R đạo văn & lạc đề, tỉ lệ đào sâu & `0%` lặp `UC-03`, bắt câu bẫy `≥ 85%` & loại nhầm `≤ 15%` trên `rl_validator_trap/`, `≥ 70%` giờ học & `0%` trùng bộ nhớ `UC-05`, Moderator `100%`/`0%` & `MAE_council ≤ MAE_single`, `100%` chặn `SEC-01..07`, token/USD/độ trễ theo UC).
  * `evals/run_all.py`: 1 lệnh duy nhất `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports [--mock|--live]` chạy trên bản sao `BANK_DIR` và DB tạm (`tmp_path`); kèm cache tệp JSONL gọn (~15 dòng tại `data/runtime/eval_cache.jsonl`, không tạo module/SQLite DB thứ hai).
  * Hỗ trợ đối sánh `v1_baseline` (lỗi trích dẫn/schema ghi nhận vào `quote_valid_rate` giảm, không crash runner) vs `v2_harness_enhanced` và `UC-02` vs `UC-07`; xuất JSON + Markdown (kèm `model_id`, `prompt_version`, `dataset_version`) vào `evals/reports/` và tự xuất `≥ 01` trace ẩn danh hóa/UC vào `traces/`.
* **Tiêu chí hoàn thành (`DoD`):** `pytest tests/unit/test_evals.py` và `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --mock` chạy trọn gói, xuất đủ báo cáo và `≥ 7` tệp trace ẩn danh (`0` rò rỉ nội dung bài làm/PII).

### `T21` — Nghiệm thu Live API, Tổng hợp Tài liệu & Bàn giao
* **Phụ trách:** Lê Thiện *(điều phối cả nhóm)* | **Phụ thuộc:** `T19a`..`T19f`, `T20`
* **Tệp tạo/sửa:** `tests/integration/test_live_smoke.py` *(chạy hồi quy, đã tạo ở `T06`)*, `docs/architecture.md` *(điền Mục 5)*, `README.md`, `AGENTS.md`, `traces/*.json`.
* **Yêu cầu kỹ thuật:**
  * Yêu cầu `.env` có `GEMINI_API_KEY`; chạy:
    1. `python scripts/prepare_assets.py --descriptors --audio --index --placement-profiles` (tạo đủ `.wav` cho `L001`, `listening/parts/*` & `PLC-L-*`, xây `knowledge_index.npz`).
    2. `pytest -m live_api` (smoke test gọi thật `TIER_1`, `TIER_2`, `EMBEDDING`, `TTS`).
    3. `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live` (bao gồm kiểm chứng Recall `≥ 90%` / FP `≤ 10%` trên `PLAG-01..10` vs `IND-01..10`).
  * Điền bảng số liệu thực nghiệm `5.1`, `5.2`, `5.3` và phân tích nguyên nhân thay đổi giữa `v1` và `v2` vào [docs/architecture.md](file:///d:/ILA/docs/architecture.md#L126-L132).
  * Viết `README.md` (cài đặt, chạy Backend/Frontend/Tests/Evals, nguồn dữ liệu) và `AGENTS.md` (cấu trúc, lệnh kiểm thử, ranh giới SDD).
  * Rà soát toàn bộ danh mục bàn giao [spec.md](file:///d:/ILA/spec.md#L1535-L1544) (`0` commit `.env`, `data/runtime/`, `GEN-*`, PII).
* **Tiêu chí hoàn thành (`DoD`):** Toàn bộ `pytest` + `vitest` + `vite build` xanh; báo cáo `evals/reports/` đạt ngưỡng nghiệm thu `spec.md` §5.2; đủ `≥ 1` trace ẩn danh mỗi UC trong `traces/`.

---

## MA TRẬN TRUY VẾT PHỦ `100%` YÊU CẦU `P1` (`spec.md` ↔ `tasks.md`)

| Hạng mục `spec.md` (`P1`) | Mã Task thực hiện | Kiểm thử / Nghiệm thu |
| :--- | :--- | :--- |
| `13` Domain Schemas & `15` P1 Tools | `T02`, `T10a` | `test_schemas.py`, `test_tool_gateway.py` |
| `04` Reusable Skills (`writing`, `reading-item`, `speaking`, `study-plan`) | `T09`, `T10a` | `test_skills.py` (`0%` giao `evals/`) |
| `UC-01` Placement + `EC-01.1..01.5` | `T03`, `T07`, `T08`, `T14`, `T19a` | `test_uc01_placement.py`, `evals` |
| `UC-02` Writing + `vn_error_notes` (`F02.9`) + `EC-02.1..02.6` | `T03`, `T07`, `T12`, `T19c` | `test_uc02_writing.py`, `evals` |
| `UC-03` Speaking Mock + `EC-03.1..03.5` | `T15a`, `T19d` | `test_uc03_speaking.py`, `evals` |
| `UC-04` R/L Gen (2-Layer + TTS) & Practice + `EC-04.1..04.5` | `T03`, `T06`, `T07`, `T15b`, `T19b` | `test_uc04_rl.py`, `evals` |
| `UC-05` Memory, Plan (`≥ 70%`), Manual Toggle & Retention (`F05.8`) + `EC-05.1..05.5` | `T04`, `T11`, `T19e` | `test_uc05_memory_plan.py`, `test_db.py` |
| `UC-07` Parallel Council + Moderator + `EC-07.1..07.5` | `T03`, `T12`, `T13`, `T19c` | `test_uc07_council.py`, `evals` |
| `UC-10` Weekly Report (`LangGraph` + `SqliteSaver`), Review & Class + `EC-10.1..10.5` | `T04`, `T05`, `T16`, `T17`, `T19f` | `test_uc10_report_review.py`, `TeacherPage.test.tsx` |
| Security Red-Team `SEC-01..07`, RBAC, Nonce-XML, Immutable Audit | `T04`, `T05`, `T10a`, `T10b`, `T17` | `test_security.py`, `test_assistant_agent.py`, `test_security_redteam.py` |
| Web UI Parity, Real-time Stepper, Assistant Chat | `T10b`, `T17`, `T18`, `T19a`..`T19f` | `textParity.test.ts`, `components.test.tsx`, `vite build` |
| Automated Eval, `v1` vs `v2` Regression, `UC-02` vs `UC-07`, Deliverables | `T20`, `T21` | `evals.run_all`, `test_live_smoke.py`, `traces/` |
