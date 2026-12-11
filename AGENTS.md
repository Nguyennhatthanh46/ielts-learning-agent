# AGENTS.md — IELTS Learning Agent (`ILA`)

Hướng dẫn kỹ thuật dành cho Coding Agents làm việc trên kho mã nguồn **IELTS Learning Agent** (đồ án môn SE373 — Agentic AI, phạm vi `P1`).

---

## 1. Ranh giới SDD & Nguyên tắc Cốt lõi (`constitution.md`)

1. **Nguồn sự thật duy nhất (`Spec-Driven Development`):**
   * Thứ tự phụ thuộc bất biến: [spec.md](spec.md) → [plan.md](plan.md) → [tasks.md](tasks.md) → `tests/` → `code`.
   * Khi thay đổi yêu cầu nghiệp vụ, bắt buộc cập nhật `spec.md` trước rồi mới đồng bộ `plan.md`, `tasks.md`, `tests` và mã nguồn.
   * Chỉ triển khai phạm vi **`P1`** trong `spec.md`; không tự ý cài đặt `P2`/`P3`, không thêm Docker, Redis, Postgres hay lớp trừu tượng thừa (`Ponytail Ultra`).
2. **Dừng và hỏi khi mơ hồ:** Nếu phát hiện bất kỳ điểm nào chưa rõ hoặc mâu thuẫn giữa `spec.md`, `plan.md`, `tasks.md` và mã nguồn, dừng lại xác nhận với người dùng trước khi sửa.
3. **Quy tắc ngôn ngữ bắt buộc:**
   * **System/User Prompts cho LLM:** Tiếng Anh (`100%`).
   * **Comments & Docstrings trong code:** Tiếng Anh (`100%`).
   * **Giao diện (`frontend/`) & nội dung báo cáo:** Mặc định Tiếng Việt; giữ nguyên Tiếng Anh cho thuật ngữ khảo thí IELTS, tên tiêu chí chấm, đề bài và trích dẫn bài làm (`quote`).
   * **Tài liệu kỹ thuật (`docs/`, `README.md`, `AGENTS.md`):** Súc tích, chính xác, không văn mẫu lan man.

---

## 2. Cấu trúc Kho Mã nguồn & Bất biến Kiến trúc

Hệ thống chạy trong **1 tiến trình FastAPI đồng bộ** kết nối SQLite WAL cục bộ và Google Gemini API (`google-genai`) hoặc Groq (REST tương thích OpenAI qua `httpx`), chọn bằng `LLM_PROVIDER` / `EMBEDDING_PROVIDER` / `TTS_PROVIDER`, chia thành `16` module backend phẳng và các tệp frontend phẳng liệt kê dưới đây:

* `backend/` (DAG một chiều, cấm import vòng):
  * `config.py` → `schemas.py` (`13` Domain Schemas + DTOs) → `deterministic.py` (`0` I/O, `0` LLM) → `db.py` (`ila.db` 11 bảng + 3 SQLite Triggers bất biến + `uc10_checkpoints.db` riêng cho `SqliteSaver`) → `security.py` (live RBAC `X-Demo-User`, media path containment, `Nonce-XML`, trace sanitizer, `record_audit_log`) → `llm.py` (`GeminiClient` dùng `response_json_schema`, `GroqClient`, `HashEmbeddingClient`, `CompositeLLMClient`, `build_llm_client` + `FakeLLMClient` an toàn luồng) → `knowledge.py` (`BankService` Startup Gate + khóa 3 chiều đáp án/script/placement + `KnowledgeIndex` `.npz`) → `harness.py` (`ToolGateway` 15 công cụ `P1`, `LoopDetector`, `RunTracer`, `BoundedSelfCorrection <= 2`, `SkillRegistry`, `ContextBuilder`, `AttemptService`, `AssistantAgent <= 5` bước) → `uc01_placement.py`, `uc02_writing.py`, `uc03_speaking.py`, `uc04_reading_listening.py`, `uc05_memory_plan.py`, `uc07_council.py`, `uc10_report_review.py` → `app.py`.
* `frontend/src/` (tệp phẳng):
  * `main.tsx`, `App.tsx`, `api.ts`, `textParity.ts`, `components.tsx`, `motion.ts`, `PlacementPage.tsx`, `ReadingListeningPage.tsx`, `WritingPage.tsx`, `SpeakingPage.tsx`, `PlanProgressPage.tsx`, `TeacherPage.tsx`, `LandingPage.tsx`, `LandingBento.tsx`, `LandingFx.tsx`, `LandingHeroScene.tsx`, `AgentBots.tsx`, `SiteFooter.tsx` (kèm các tệp kiểm thử `*.test.ts(x)`).
* `skills/`: 4 kỹ năng chuẩn hóa tiếng Anh (`writing-assessment`, `reading-item-generation`, `speaking-examiner`, `study-plan`).
* `scripts/prepare_assets.py`: CLI chuẩn bị `120` Band Descriptors, `14` tệp `.wav` tĩnh, `data/runtime/knowledge_index.npz`, `evals/datasets/placement_profiles.jsonl` và dọn dữ liệu `12` tháng.
* `evals/`: Bộ dữ liệu kiểm chuẩn (`datasets/`), hàm đo (`metrics.py`) và trình chạy thống nhất (`run_all.py`).
* `traces/`: Tối thiểu `01` trace mẫu đã ẩn danh hóa cho mỗi Use Case (`uc01`..`uc05`, `uc07`, `uc10`).

### Các bất biến kỹ thuật không được phá vỡ
* **Tính toán tất định & Parity Python ↔ TypeScript:** Không dùng LLM để đếm từ, làm tròn Band (`round_ielts_half` bằng `Decimal`), chấm câu hỏi đáp án cố định, tính chỉ số `[start_char, end_char]` hay kiểm tra tỉ lệ giờ học `≥ 70%`. Mọi thay đổi ở `backend/deterministic.py` liên quan văn bản phải giữ khớp `100%` với `frontend/src/textParity.ts` qua `tests/fixtures/text_parity.json`.
* **FastAPI Sync Routes:** Toàn bộ route chạm SQLite hoặc LLM trong `backend/app.py` bắt buộc khai báo `def` (cấm `async def`) để không chặn polling `GET /api/runs/{run_id}`.
* **An toàn & Tách quyền:** Đầu vào người học đưa vào prompt phải bọc `wrap_untrusted` (`<untrusted_input_{nonce}>`); ẩn hoàn toàn điểm Band đối với `learner` khi `status == "pending_review"`; khóa cứng nút & API `Approve` của `teacher` khi `overall_band is None`; không bao giờ ghi nội dung bài làm thô (`FORBIDDEN_TRACE_KEYS`) hoặc PII vào `execution_traces` / `traces/*.json`.

---

## 3. Quy trình Kiểm thử (`Per-Task TDD`) & Lệnh Chuẩn

Tuân thủ [docs/testing_workflow.md](docs/testing_workflow.md): mọi thay đổi ở lõi tính toán, bảo mật và Use Case áp dụng **Test-First (`Red → Green`)**; chỉ đánh dấu hoàn thành khi `100%` bài kiểm thử xanh.

```powershell
# 1. Hồi quy Backend offline (0 API quota — dùng FakeLLMClient & SQLite tmp_path)
pytest -m "not live_api"

# 2. Kiểm tra kiểu, unit/parity tests & production build cho Frontend
cd frontend; npx tsc --noEmit; npx vitest run; npm run build; cd ..

# 3. Chuẩn bị tài nguyên tĩnh & chỉ mục vector (cần GEMINI_API_KEY trong .env)
python scripts/prepare_assets.py --descriptors --audio --index --placement-profiles

# 4. Smoke test gọi trực tiếp Google Gemini API (TIER_1, TIER_2, EMBEDDING 768, TTS WAV & UC-02 spot-check)
pytest -m live_api -v

# 5. Đánh giá tự động & đối sánh hồi quy v2_harness_enhanced vs v1_baseline
python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --mock
python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live
```

---

## 4. Vệ sinh Kho Mã nguồn & Bàn giao (`Git Hygiene`)

* **Tuyệt đối không commit:** `.env`, `data/runtime/*` (`ila.db`, `uc10_checkpoints.db`, `knowledge_index.npz`, `eval_cache.jsonl`), `evals/reports/*`, `frontend/node_modules/`, `frontend/dist/`, các đề/audio sinh động `GEN-*.json` / `GEN-*.wav`, hoặc bất kỳ dữ liệu cá nhân thật (`PII`) nào.
* **Kiểm định nguồn dữ liệu:** Mọi mục trong `data/bank/` và `evals/datasets/` phải có đủ `source` và `license` hợp lệ để vượt qua Startup Gate của `BankService` (đối chiếu [docs/data_sources.md](docs/data_sources.md)).
