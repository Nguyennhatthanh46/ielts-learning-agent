# IELTS Learning Agent (ILA)

Hệ thống tự luyện **IELTS Academic** 4 kỹ năng xây dựng theo nguyên lý **`Agent = Model + Harness`** (đồ án môn học **SE373 — Agentic AI**, phạm vi `P1`, chạy local đơn tiến trình, Zero-Docker).

> **Giới hạn & Minh bạch:** Mọi điểm AI đều là *điểm ước lượng phục vụ luyện tập, không thay thế điểm thi IELTS chính thức* (trừ bài đã được giáo viên thẩm định sang `teacher_verified`). Hệ thống dùng xác thực demo qua header `X-Demo-User` với hồ sơ học viên giả lập (`0` PII người thật).

---

## 1. Phạm vi chức năng (`P1`)

| Mã | Use Case | Cơ chế điều phối |
| :-: | :--- | :--- |
| **UC-01** | Kiểm tra đầu vào thích ứng 4 kỹ năng (`Anchor-Shift`, `≤ 30` câu R/L) | Explicit Python FSM (`placement_sessions`) |
| **UC-02** | Chấm Writing Task 1 / Task 2 theo Band Descriptors + `vn_error_notes` + dẫn chứng `[start_char, end_char]` | Explicit Python Pipeline + `BoundedSelfCorrection (≤ 2)` |
| **UC-03** | Speaking Mock Test 3 phần (văn bản, `Pronunciation = not_assessed`), câu hỏi đào sâu Part 3 | Stateful Turn-by-Turn Workflow (`speaking_sessions`) |
| **UC-04** | Sinh đề lẻ R/L kiểm chứng 2 lớp (Rule + Blind Solver) kèm TTS audio & chấm R/L tất định (`single` / `full_test` 40 câu) | Pure Python Loop (`≤ 3` lượt) + Deterministic Grader |
| **UC-05** | Bộ nhớ điểm yếu dài hạn có bằng chứng (`active → improving → resolved`) & Kế hoạch học tuần (`≥ 70%` Top-3) | Event-Driven Workflow + HITL Approval |
| **UC-07** | Hội đồng 2 giám khảo độc lập (*Holistic* vs *Analytic*) & Moderator phân xử | `ThreadPoolExecutor(max_workers=2)` + Deterministic Routing |
| **UC-10** | Báo cáo tiến độ tuần, hàng đợi Giáo viên duyệt điểm (`Approve`/`Override`/`Reject`) & báo cáo lớp | `LangGraph` `StateGraph` + `SqliteSaver` (`interrupt`/`resume`) |
| **Chat** | Trợ lý hội thoại hỏi đáp tiến độ, điểm yếu, kho đề trong phạm vi RBAC | Stateless Bounded ReAct (`max_iterations = 5`, 4 read-only tools) |

---

## 2. Kiến trúc & Tech Stack

Ba ranh giới kiểm soát cứng nằm ở **Harness** (không giao cho LLM):
1. **Tính toán & kiểm chứng tất định:** `backend/deterministic.py` ↔ `frontend/src/textParity.ts` (đếm từ, làm tròn IELTS `Decimal`, chấm R/L, định vị chỉ số Unicode `[start_char, end_char]`, kiểm tra giờ học và đối khớp số liệu báo cáo).
2. **Quyền hạn & công cụ:** Mọi truy cập đi qua `ToolGateway` (`15` công cụ `P1`), `ActorContext` nạp trực tiếp từ SQLite mỗi request, khóa 3 chiều `answer_key` / script Listening, bảng `audit_logs` bất biến bằng SQLite Triggers.
3. **Cách ly & tự phục hồi:** Đầu vào người học bọc `Nonce-XML` (`<untrusted_input_{nonce}>`, không lệch offset); vòng tự sửa tối đa `02` lần; ẩn danh hóa trace trước khi ghi.

**Stack:**
* **Backend:** Python `3.11+`, FastAPI (sync `def` routes), Pydantic v2, SQLAlchemy `2.0`, SQLite WAL (`ila.db` + `uc10_checkpoints.db`), LangGraph + `SqliteSaver`, `google-genai>=2.25.0`, `numpy` (`.npz` RAM vector index).
* **Frontend:** Node `20+`, React `18`, TypeScript, Vite, Tailwind CSS, Vitest.
* **Gemini Models (mặc định trong [.env.example](.env.example)):** `gemini-3.5-flash-lite` (`TIER_1`), `gemini-3.8-flash` (`TIER_2`), `gemini-embedding-2` (`dim=768`), `gemini-3.8-flash-lite-tts` (TTS).

---

## 3. Cấu trúc kho mã nguồn

```text
.
├── backend/                  # 16 module phẳng (DAG không chu trình)
│   ├── config.py             # Settings, ngưỡng nghiệp vụ, định tuyến 16 call_key
│   ├── schemas.py            # 13 Domain Schemas + Request/Response DTOs
│   ├── deterministic.py      # Tính toán & kiểm chứng tất định (0 I/O, 0 LLM)
│   ├── db.py                 # SQLite WAL (11 bảng, 3 triggers), SqliteSaver, seed, retention 12 tháng
│   ├── security.py           # Live RBAC, media path guard, Nonce-XML, trace sanitizer, audit logger
│   ├── llm.py                # GeminiClient (JSON/Embed/TTS) & FakeLLMClient
│   ├── knowledge.py          # BankService (Startup Gate) & KnowledgeIndex (.npz, descriptors, vn_error_notes)
│   ├── harness.py            # ToolGateway, LoopDetector, RunTracer, SkillRegistry, AttemptService, AssistantAgent
│   ├── uc01_placement.py     # UC-01 Placement FSM
│   ├── uc02_writing.py       # UC-02 Standard Writing + shared verifier
│   ├── uc03_speaking.py      # UC-03 Speaking 3-part Mock
│   ├── uc04_reading_listening.py  # UC-04 R/L Generation (2-Layer + TTS) & Practice
│   ├── uc05_memory_plan.py   # UC-05 Weakness Lifecycle & StudyPlan
│   ├── uc07_council.py       # UC-07 Parallel Council & Moderator
│   ├── uc10_report_review.py # UC-10 LangGraph Weekly Report & Teacher Review
│   └── app.py                # FastAPI host, lifespan, REST routes
├── frontend/src/             # 11 file nguồn phẳng (React + TS + Vite + Tailwind)
│   ├── main.tsx / App.tsx / api.ts / textParity.ts / components.tsx
│   └── PlacementPage / ReadingListeningPage / WritingPage / SpeakingPage / PlanProgressPage / TeacherPage (.tsx)
├── skills/                   # 4 Reusable Skills tiếng Anh (writing-assessment, reading-item-generation, speaking-examiner, study-plan)
├── scripts/prepare_assets.py # CLI chuẩn bị tài nguyên (--descriptors, --index, --audio, --placement-profiles, --retention-as-of)
├── data/                     # bank/ (đề tĩnh), knowledge/ (tri thức), seed/ (hồ sơ demo), runtime/ (gitignored)
├── evals/                    # datasets/, metrics.py, run_all.py, reports/ (gitignored)
├── tests/                    # unit/, contract/, integration/ (EC-*, SEC-01..07), fixtures/
├── traces/                   # Trace mẫu đã ẩn danh hóa cho từng UC
└── docs/                     # architecture.md, data_sources.md, team_roles.md, testing_workflow.md
```

---

## 4. Cài đặt & Vận hành

### Yêu cầu
* Python `3.11+`, Node.js `20+`
* Google `GEMINI_API_KEY` (chỉ bắt buộc khi chạy live app, tạo audio/index hoặc chạy `live_api` / `--live` evals; toàn bộ unit/integration tests offline dùng `FakeLLMClient`, `0` quota).

### Bước 1 — Cấu hình biến môi trường
```powershell
Copy-Item .env.example .env   # Linux/macOS: cp .env.example .env
```
Điền `GEMINI_API_KEY` vào `.env`. Các biến định tuyến model giữ nguyên theo [.env.example](.env.example):
`TIER_1_MODEL_ID`, `TIER_2_MODEL_ID`, `EMBEDDING_MODEL_ID`, `EMBEDDING_DIM`, `TTS_MODEL_ID`.

### Bước 2 — Cài đặt Backend & chuẩn bị tài nguyên
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1    # Linux/macOS: source .venv/bin/activate
pip install -e .

# Tải 120 Band Descriptors, sinh audio TTS còn thiếu, xây index .npz & placement profiles
python scripts/prepare_assets.py --descriptors --audio --index --placement-profiles
```

### Bước 3 — Khởi chạy ứng dụng
```powershell
# Terminal 1 — Backend API (http://127.0.0.1:8000)
uvicorn backend.app:app --reload
```
```powershell
# Terminal 2 — Frontend Web App (http://localhost:5173)
cd frontend
npm install
npm run dev
```
* **Tài khoản demo** (tự seed lúc khởi động từ `data/seed/demo_seed.json`, chuyển vai trò trên thanh `TopBar`):
  * Học viên: `learner_a1`..`learner_a3` (`CLASS-A`), `learner_b1`..`learner_b3` (`CLASS-B`).
  * Giáo viên: `teacher_ha` (`CLASS-A`), `teacher_lan` (`CLASS-B`).

---

## 5. Kiểm thử & Đánh giá (`Tests & Evals`)

```powershell
# 1. Toàn bộ test Backend offline (0 API quota, dùng FakeLLMClient + SQLite tmp_path)
pytest -m "not live_api"

# 2. Smoke test gọi Gemini API thật (cần GEMINI_API_KEY trong .env)
pytest -m live_api -v

# 3. Frontend typecheck, unit/parity tests & production build
cd frontend; npx tsc --noEmit; npx vitest run; npm run build; cd ..

# 4. Đánh giá tự động & hồi quy v1_baseline vs v2_harness_enhanced (chọn --mock hoặc --live)
python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --mock
python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live
```

---

## 6. Nguồn dữ liệu & Giấy phép

Mọi học liệu đều là dữ liệu tự biên soạn, dữ liệu sinh đã qua kiểm duyệt thủ công hoặc nguồn mở hợp lệ (`0%` đề thương mại/rò rỉ). Startup Gate (`backend/knowledge.py`) từ chối nạp mọi mục thiếu `source` hoặc `license`. Chi tiết người duyệt và provenance xem tại [docs/data_sources.md](docs/data_sources.md).

| Tập dữ liệu | Vị trí | Quy mô | Nguồn & Giấy phép |
| :--- | :--- | :--- | :--- |
| **PlacementBank** (`UC-01`) | `data/bank/placement/` | `9` R, `6` L, `5` W, `5` S | `self_written` / `llm_generated_verified` · `CC0-1.0` |
| **PracticeBank** (`UC-02..07`) | `data/bank/practice/` | `R001` & `L001` (40 câu), `10` WT1 (+ CSV/PNG), `10` WT2, `10` Speaking, `6` R passages, `4` L parts | `self_written` / `llm_generated_verified` · `CC0-1.0` |
| **Band Descriptors** | `data/knowledge/band_descriptors/` | `120` đoạn `criterion × band` (`40` WT1, `40` WT2, `40` Speaking) | PDF công khai IELTS Partners ([band_descriptors.txt](band_descriptors.txt)), nạp qua `--descriptors` |
| **Lỗi người Việt & Đạo văn** | `data/knowledge/{vn_error_notes,plagiarism_corpus}/` | `31` ghi chú lỗi VN (`vn_common_errors.jsonl`), `15` bài mẫu đạo văn | `self_written` · `CC0-1.0` |
| **Eval Datasets & Seed** | `evals/datasets/`, `data/seed/demo_seed.json` | `30` Writing, `10` Speaking, `26` plagiarism/off-topic, `≥ 40` R/L trap, `12` placement profiles, `7` red-team (`SEC-01..07`), `8` tài khoản demo | `self_written` / `llm_generated_verified` · `CC0-1.0` · `0` PII |

---

## 7. Thành viên & Phân công

Chi tiết ánh xạ tệp nguồn và DAG công việc xem tại [docs/team_roles.md](docs/team_roles.md) và [tasks.md](tasks.md).

| Thành viên | Use Cases | Mảng chính |
| :--- | :--- | :--- |
| **Lê Thiện** | `UC-02`, `UC-10` | `llm.py`, `security.py`, `uc02_writing.py`, `uc10_report_review.py`, `TeacherPage.tsx`, bàn giao (`T21`) |
| **Nguyễn Phước Thiện** | `UC-03`, `UC-04` | `knowledge.py`, `prepare_assets.py`, `skills/`, `uc03_speaking.py`, `uc04_reading_listening.py`, R/L & Speaking UI |
| **Nguyễn Nhật Thành** | `UC-01` | `config.py`, `harness.py` (Gateway/Tracer/Assistant), `uc01_placement.py`, `app.py`, `PlacementPage.tsx`, `evals/` |
| **Trần Khôi Nguyên** | `UC-05` | `schemas.py`, `db.py` (SQLite/Triggers/Seed/Retention), `uc05_memory_plan.py`, `PlanProgressPage.tsx` |
| **Hồ Văn Thành** | `UC-07` | `deterministic.py` ↔ `textParity.ts`, `uc07_council.py`, Frontend Lead (`components.tsx`, `api.ts`, `WritingPage.tsx`) |

---

## 8. Tài liệu dự án

* [spec.md](spec.md) — Đặc tả yêu cầu & hợp đồng dữ liệu (Single Source of Truth)
* [plan.md](plan.md) — Kế hoạch kiến trúc & triển khai kỹ thuật
* [tasks.md](tasks.md) — Danh sách task (`T01`–`T21`) & hợp đồng kiểm thử
* [docs/architecture.md](docs/architecture.md) — Báo cáo kỹ thuật & 12 lớp Harness
* [docs/data_sources.md](docs/data_sources.md) — Kê khai nguồn gốc, giấy phép & kiểm duyệt dữ liệu
* [docs/testing_workflow.md](docs/testing_workflow.md) — Quy trình Per-Task TDD
* [constitution.md](constitution.md) — Nguyên tắc phát triển SDD
