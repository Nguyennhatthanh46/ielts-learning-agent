# KẾ HOẠCH KIẾN TRÚC VÀ TRIỂN KHAI KỸ THUẬT (`IMPLEMENTATION PLAN`)
## HỆ THỐNG IELTS LEARNING AGENT (ACADEMIC) — PHẠM VI `P1`

> **Nguồn sự thật:** Bám sát `100%` [spec.md](file:///d:/ILA/spec.md) (`P1` scope), [constitution.md](file:///d:/ILA/constitution.md) (`SDD` + `Ponytail Ultra`) và [.env.example](file:///d:/ILA/.env.example). Chưa triển khai `P2`/`P3` (`SRS`, `STT/Voice Speaking`, chế độ thi nghiêm ngặt, xuất PDF, đóng góp đề qua UI, Hội đồng Speaking), nhưng giữ nguyên các trường tương thích schema (`modality = "text"`).

---

## PHẦN 1: KIẾN TRÚC TỔNG THỂ, CÔNG NGHỆ VÀ CẤU HÌNH

### 1.1. Nguyên lý thiết kế (`Agent = Model + Harness` + `Ponytail Ultra`)
* **Tối giản đúng phạm vi đồ án:** Chạy local đơn tiến trình (`Zero-Docker`), không dùng Redis/Celery/background job queue, không dùng Vector DB server tách biệt. Dữ liệu quan hệ lưu trong SQLite WAL (`data/runtime/ila.db`), checkpoint LangGraph riêng cho `UC-10` tách nhẹ sang `data/runtime/uc10_checkpoints.db` (tránh tranh chấp write lock SQLite trên Windows); vector tri thức (`< 500` bản ghi) lưu bằng `numpy` `.npz` nạp trực tiếp trên RAM (`< 0.5 ms`/truy vấn).
* **Chọn đúng mức tự chủ điều phối:**
  * Dùng **`LangGraph`** đúng tại `01` luồng thực sự cần cơ chế tạm dừng/tiếp tục bền vững: **`UC-10`** (`interrupt` / `Command(resume=...)` qua `SqliteSaver`).
  * Dùng **Python workflow / vòng lặp tường minh** cho `UC-01` (FSM thích ứng), `UC-02` (pipeline chấm đơn), `UC-03` (stateful turn-by-turn), `UC-04` (vòng lặp `for attempt in range(3)`), `UC-05` (event-driven memory & plan), **`UC-07`** (`ThreadPoolExecutor(max_workers=2)` chạy song song 2 giám khảo cách ly + định tuyến `if/else` Moderator) và `AssistantAgent` (vòng lặp ReAct giới hạn `5` bước).
* **3 ranh giới cứng:** (1) Mọi tính toán/kiểm chứng nằm ở `backend/deterministic.py`, (2) Mọi truy cập công cụ/dữ liệu đi qua `ToolGateway` + `ActorContext` + `RBAC`, (3) Mọi đầu vào không tin cậy cách ly bằng `Nonce-XML` không làm lệch chỉ số ký tự gốc.

### 1.2. Tech Stack & Thư viện tối thiểu
* **Backend (Python `3.11+`):** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy>=2.0`, `langgraph`, `langgraph-checkpoint-sqlite`, `google-genai>=2.25.0`, `numpy`, `pypdf` *(dùng cho script trích xuất PDF Band Descriptors; đổi ngay sang `pdfplumber` ở `T08` nếu `pypdf` dính 4 cột bảng)*, `pytest`, `httpx`.
* **Frontend (Node `20+`):** `react` `18`, `typescript`, `vite`, `tailwindcss`, `vitest`, `@testing-library/react`. Không dùng Redux/Zustand/React Query — dùng React state/Context + module `api.ts` gọn nhẹ.

### 1.3. Cấu hình môi trường & Định tuyến Model
* **[.env.example](file:///d:/ILA/.env.example) giữ tối giản `06` biến:**
  `GEMINI_API_KEY`, `TIER_1_MODEL_ID=gemini-3.5-flash-lite`, `TIER_2_MODEL_ID=gemini-3.8-flash`, `EMBEDDING_MODEL_ID=gemini-embedding-2`, `EMBEDDING_DIM=768`, `TTS_MODEL_ID=gemini-3.8-flash-lite-tts`.
* **Giá trị mặc định trong `backend/config.py`** (`Settings(BaseSettings)`, cho phép ghi đè qua biến môi trường khi chạy test/eval):
  * *Đường dẫn & Múi giờ:* `DATABASE_URL="sqlite:///./data/runtime/ila.db"`, `CHECKPOINT_DB_PATH="./data/runtime/uc10_checkpoints.db"`, `KNOWLEDGE_INDEX_PATH="./data/runtime/knowledge_index.npz"`, `BANK_DIR="./data/bank"`, `KNOWLEDGE_DIR="./data/knowledge"`, `SEED_DIR="./data/seed"`, `APP_TIMEZONE="Asia/Ho_Chi_Minh"`, `CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]`.
  * *Ngưỡng nghiệp vụ:* `PLAGIARISM_THRESHOLD=0.80`, `BANK_DEDUP_THRESHOLD=0.90`, `SPEAKING_REPEAT_THRESHOLD=0.82`, `WEAKNESS_MERGE_THRESHOLD=0.82`, `CLASS_WEAKNESS_CLUSTER_THRESHOLD=0.82`, `SCORE_JUMP_THRESHOLD=1.5`, `HOURS_PER_HALF_BAND=100`, `INACTIVE_RETENTION_DAYS=365`.
  * *Giới hạn Harness & Chi phí ước tính (USD / 1M tokens):* `MAX_SELF_CORRECTION_RETRIES=2`, `MAX_TRANSPORT_RETRIES=2`, `LLM_TIMEOUT_SECONDS=45`, `TTS_TIMEOUT_SECONDS=120`, `TIER_1_INPUT_PRICE_PER_1M=0.10`, `TIER_1_OUTPUT_PRICE_PER_1M=0.40`, `TIER_2_INPUT_PRICE_PER_1M=0.30`, `TIER_2_OUTPUT_PRICE_PER_1M=2.50`.
  * *Nhãn nguồn điểm bất biến (`spec.md` §2.2):* `DISCLAIMER_AI = "Điểm ước lượng do AI chấm, chỉ dùng để luyện tập, không thay thế điểm thi chính thức"`, `DISCLAIMER_TEACHER = "Điểm đã được giáo viên duyệt"`.

* **Bảng định tuyến Model & Nhiệt độ (thống nhất `100%` toàn hệ thống):**

| Mã tác vụ (`call_key`) | Use Case | Tier / Model | `temperature` | Ghi chú |
| :--- | :---: | :---: | :---: | :--- |
| `uc01_writing_diag` | `UC-01` | `TIER_1` | `0.0` | Chẩn đoán Writing đầu vào (`min_words=100`, không plagiarism/pending) |
| `uc01_speaking_diag` | `UC-01` | `TIER_1` | `0.0` | Chẩn đoán Speaking Part 1 (`FC/LR/GRA`, bỏ `Pronunciation`) |
| `uc02_writing_grade` | `UC-02` | `TIER_2` | `0.0` | Chấm chuẩn Writing Task 1/2 + CSV + `vn_error_notes` |
| `uc03_classify_turn` | `UC-03` | `TIER_1` | `0.0` | Phân loại lượt thí sinh (hợp lệ / lạc chủ đề / đòi lộ đề / nhắc lại) & rút `candidate_points` |
| `uc03_next_question` | `UC-03` | `TIER_1` | `0.2` | Sinh câu gợi mở ngắn hoặc câu đào sâu Part 3 từ `candidate_points` |
| `uc03_speaking_grade` | `UC-03` | `TIER_2` | `0.0` | Chấm transcript cuối phiên + `vn_error_notes` |
| `uc04_topic_safety` | `UC-04` | `TIER_1` | `0.0` | Kiểm duyệt an toàn chủ đề + trả `03` chủ đề học thuật thay thế |
| `uc04_generate_item` | `UC-04` | `TIER_2` | `0.3` | Sinh bài lẻ `single_passage` / `single_part` |
| `uc04_blind_solver` | `UC-04` | `TIER_2` | `0.0` | Giải mù Lớp 2 (dùng `TIER_2` để tránh false-reject `> 15%` trên câu đúng) |
| `uc05_extract_weaknesses` | `UC-05` | `TIER_1` | `0.0` | Trích xuất điểm yếu có bằng chứng `quote` từ bài Writing/Speaking `scored` |
| `uc05_generate_plan` | `UC-05` | `TIER_2` | `0.0` | Sinh `StudyPlan` tuân thủ trần giờ & `≥ 70%` Top-3 `active` (có fallback code) |
| `uc07_examiner_a` | `UC-07` | `TIER_2` | `0.0` | Persona *Holistic* (đánh giá tổng thể từ tiêu chí xuống), chỉ đọc, cách ly |
| `uc07_examiner_b` | `UC-07` | `TIER_2` | `0.2` | Persona *Analytic* (phân tích dẫn chứng từ câu chữ lên), chỉ đọc, cách ly |
| `uc07_moderator` | `UC-07` | `TIER_2` | `0.0` | Phân xử từ bài gốc (Nonce-XML) + 2 bản chấm A, B |
| `uc10_recommendations` | `UC-10` | `TIER_1` | `0.0` | Sinh `next_week_recommendations` tiếng Việt bám sát số liệu đã xác thực (bỏ qua nếu tuần rỗng) |
| `assistant_chat` | Chat | `TIER_1` | `0.0` | Vòng lặp ReAct giới hạn `5` bước, chỉ gọi 4 công cụ đọc trong phạm vi RBAC |

### 1.4. Cấu trúc Kho mã nguồn & DAG phụ thuộc
Thiết kế module phẳng, không tạo cây thư mục con dư thừa; phân tách rõ theo từng UC để nhóm phát triển song song không xung đột:

```text
d:\ILA\
├── .env.example / .gitignore / pyproject.toml / README.md / AGENTS.md
├── constitution.md / spec.md / plan.md / tasks.md / band_descriptors.txt
├── backend/                          # 16 module phẳng (DAG không chu trình)
│   ├── __init__.py
│   ├── config.py                     # Settings, ngưỡng, bảng giá, hằng số disclaimer
│   ├── schemas.py                    # 13 Domain Schemas (spec.md), Request models, AttemptSummary/Detail (assessment: dict|None), 5 shared Response DTOs & ApiErrorResponse
│   ├── deterministic.py              # Mọi hàm tính toán, chấm R/L, kiểm chứng quote/L1/plan/council/report
│   ├── db.py                         # SQLite WAL (ila.db), 11 bảng ORM, 3 triggers bất biến, SqliteSaver (uc10_checkpoints.db), seed, retention 12 tháng
│   ├── security.py                   # Live ActorContext, RBAC, media path guard, Nonce-XML, sanitizer, record_audit_log
│   ├── llm.py                        # GeminiClient (Tier-1/2 JSON, Embed 768, TTS 1-2 & 3 giọng) + FakeLLMClient
│   ├── knowledge.py                  # BankService (Startup Gate, chuẩn hóa đề nội bộ) + KnowledgeIndex (Descriptors, vn_error_notes, .npz)
│   ├── harness.py                    # ToolGateway (15 P1 tools + handler injection), LoopDetector, RunTracer (RAM + 1 DB write), BoundedSelfCorrection, SkillRegistry, ContextBuilder, AttemptService, AssistantAgent
│   ├── uc01_placement.py             # UC-01 Placement FSM
│   ├── uc02_writing.py               # UC-02 Standard Writing + hàm hậu kiểm Writing dùng chung
│   ├── uc03_speaking.py              # UC-03 Speaking 3-part Mock + Transcript Grading
│   ├── uc04_reading_listening.py     # UC-04 Flow A (pure Python loop) & Flow B (R/L Practice)
│   ├── uc05_memory_plan.py           # UC-05 Weakness Lifecycle, memory_delete Cascade & StudyPlan
│   ├── uc07_council.py               # UC-07 Parallel Council (ThreadPoolExecutor) + Moderator
│   ├── uc10_report_review.py         # UC-10 LangGraph + SqliteSaver Weekly Report, Teacher Review & Class Report
│   └── app.py                        # FastAPI app, lifespan (Startup Gate, seed, retention), error handlers, REST routes
├── skills/                           # 4 Reusable Skills (English SKILL.md + references/ + examples/, 0% giao evals/)
│   ├── writing-assessment/
│   ├── reading-item-generation/
│   ├── speaking-examiner/
│   └── study-plan/
├── scripts/
│   └── prepare_assets.py             # CLI thống nhất: --descriptors | --index | --audio | --placement-profiles | --retention-as-of
├── evals/                            # datasets/, metrics.py, run_all.py (kèm JSONL cache gọn), reports/
├── tests/                            # unit/, contract/, integration/ (EC-*, SEC-01..07), fixtures/
├── traces/                           # >= 1 trace ẩn danh mẫu cho mỗi UC (Deliverable Phần 7)
├── data/                             # bank/, knowledge/, seed/, runtime/ (gitignored)
└── frontend/src/                     # 11 file nguồn phẳng (React + TS + Vite + Tailwind)
    ├── main.tsx / App.tsx / api.ts / textParity.ts / components.tsx
    └── PlacementPage.tsx / ReadingListeningPage.tsx / WritingPage.tsx / SpeakingPage.tsx / PlanProgressPage.tsx / TeacherPage.tsx
```

* **DAG phụ thuộc backend (cấm import vòng):**
  `config` → `schemas` → `deterministic` → `db` → `security` → `llm` → `knowledge` → `harness` → `uc05` → `{uc01, uc02, uc03, uc04, uc10}` (với `uc02` → `uc07`) → `app`.
* **Bổ sung `.gitignore`:** `.env`, `.venv/`, `venv/`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `*.egg-info/`, `node_modules/`, `frontend/dist/`, `data/runtime/`, `*.db-wal`, `*.db-shm`, `data/knowledge/plagiarism_corpus/raw/`, `data/bank/practice/reading/passages/GEN-*.json`, `data/bank/practice/listening/parts/GEN-*.json`, `data/bank/practice/listening/parts/audio/GEN-*.wav`, `evals/reports/`.

---

## PHẦN 2: TẦNG LƯU TRỮ, NGÂN HÀNG ĐỀ VÀ KHO TRI THỨC

### 2.1. Cơ sở dữ liệu SQLite WAL (`backend/db.py`)
* **Cấu hình kết nối:** Mỗi kết nối đặt `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;`.
* **Nguyên tắc chống `"database is locked"`:** Mọi giao dịch ghi phải **commit ngắn ngay lập tức** trước khi gọi LLM, `RunTracer`, `record_audit_log` hoặc `SqliteSaver`. Tuyệt đối không giữ write transaction mở qua lời gọi mạng/IO hoặc connection phụ.
* **`SqliteSaver` tách tệp nhẹ (`uc10_checkpoints.db`):** Mở `sqlite3.connect(CHECKPOINT_DB_PATH, check_same_thread=False)` bật `journal_mode=WAL; busy_timeout=5000;` tại FastAPI `lifespan` phục vụ duy nhất đồ thị `UC-10`, tránh tranh chấp write lock SQLite với `ila.db`.

* **11 bảng ORM (`ila.db`):**

| Bảng | Khóa & Cột chính | Vai trò & Ràng buộc |
| :--- | :--- | :--- |
| `users` | `user_id` (PK), `display_name`, `role` (`learner\|teacher`), `class_id` (null với teacher), `consent_id`, `target_band`, `exam_date`, `weekly_hours_limit`, `last_login_at`, `created_at` | Hồ sơ người dùng giả lập & mục tiêu học (`UC-05`, `F05.8`) |
| `teacher_classes` | `(teacher_id, class_id)` (composite PK, FK `users`) | Quan hệ 1 giáo viên phụ trách `1..N` lớp (`spec.md` §1.3) |
| `placement_sessions` | `session_id` (PK), `learner_id` (FK), `status` (`in_progress\|completed\|cancelled`), `current_phase`, `state_json`, `result_json`, `started_at`, `updated_at`, `completed_at` | Trạng thái phiên `UC-01` (tối đa 1 phiên `in_progress`/learner) |
| `speaking_sessions` | `session_id` (PK), `learner_id` (FK), `topic_id`, `modality`, `part` (`part1\|part2\|part3\|completed\|abandoned`), `state_json`, `attempt_id` (FK nullable), `started_at`, `updated_at`, `completed_at` | Trạng thái phiên `UC-03` kèm `part2_prep_started_at`, bộ đếm `procedural` (tối đa 1 phiên mở/learner) |
| `attempts` | `attempt_id` (PK), `learner_id` (FK), `class_id`, `uc_type` (`uc01\|uc02\|uc03\|uc04\|uc07`), `skill`, `item_id`, `question_type`, `status` (`draft\|submitted\|pending_review\|scored\|rejected\|failed`), `score_source`, `overall_band`, `is_deterministic_short` (bool), `elapsed_seconds` (int), `submission_json`, `assessment_json`, `flags_json`, `pending_reasons_json`, `escalation_payload_json`, `review_decision`, `review_reason`, `reviewed_by`, `reviewed_at`, `activity_id`, `submitted_at`, `scored_at`, `created_at`, `updated_at` | Toàn bộ lượt làm bài; duy nhất 1 `draft` trên mỗi `(learner_id, item_id)` để `submit` nâng cấp tại chỗ |
| `learner_weaknesses` | `weakness_id` (PK), `learner_id` (FK), `skill`, `scope_key`, `weakness`, `evidence_list_json`, `first_seen`, `last_seen`, `count`, `status` (`active\|improving\|resolved`), `clean_streak`, `embedding_blob` (`float32[768]`), `updated_at` | Bộ nhớ điểm yếu dài hạn `UC-05` |
| `rl_wrong_tally` | `id` (PK), `learner_id` (FK), `skill`, `question_type`, `attempt_id` (FK), `question_number`, `quote`, `consumed` (bool), `created_at` | Cộng dồn câu sai R/L chưa tiêu thụ (`≥ 2` mới tạo điểm yếu; tránh hồi sinh điểm yếu đã xóa qua `memory_delete`) |
| `study_plans` | `plan_id` (PK), `learner_id` (FK), `target_band`, `exam_date`, `weekly_hours_limit`, `approval_status`, `rejection_reason`, `feasibility_warning`, `priority_weakness_ids_json`, `weeks_json`, `created_at`, `updated_at` | Lịch học cá nhân hóa & lịch sử phê duyệt `UC-05` |
| `weekly_reports` | `report_id` (PK), `learner_id` (FK), `class_id`, `period_start`, `period_end`, `publication_status` (`awaiting_teacher_review\|published`), `pending_attempt_ids_json`, `report_json`, `thread_id` (unique), `created_at`, `updated_at`, `UNIQUE(learner_id, period_start)` | Báo cáo tuần đã đóng (không lưu bản `preview` của tuần hiện tại) |
| `audit_logs` | `log_id` (PK), `timestamp`, `actor_id`, `actor_role`, `action`, `target_id`, `old_value_json`, `new_value_json`, `reason` | Nhật ký kiểm toán bất biến `UC-10` |
| `execution_traces` | `run_id` (PK), `actor_id`, `uc_type`, `status`, `steps_json`, `tool_calls_json`, `skills_activated_json`, `descriptor_refs_json`, `tokens_in`, `tokens_out`, `estimated_cost_usd`, `latency_ms`, `termination_reason`, `started_at`, `finished_at` | Quan sát tiến trình thực thi & 5 KPI vận hành (`§2.6.3`) |

* **3 SQLite Triggers bất biến (tạo khi khởi tạo schema):**
  1. `trg_audit_logs_no_update`: `BEFORE UPDATE ON audit_logs` → `RAISE(ABORT, 'audit_logs is immutable')`.
  2. `trg_audit_logs_no_delete`: `BEFORE DELETE ON audit_logs` → `RAISE(ABORT, 'audit_logs is immutable')`.
  3. `trg_attempts_rejected_immutable`: `BEFORE UPDATE ON attempts WHEN OLD.status = 'rejected'` → `RAISE(ABORT, 'rejected attempt is immutable')`.

### 2.2. Ngân hàng đề (`BankService` trong `backend/knowledge.py`)
* **Startup Gate:** Quét đệ quy `BANK_DIR` nạp toàn bộ JSON vào chỉ mục RAM. Mọi mục đề phải qua xác thực `BankItemMetadata`:
  * Bắt buộc `source ∈ {"self_written","llm_generated_verified","open_license"}` và `license` khác rỗng (từ chối nạp nếu thiếu).
  * `bank_partition == "placement"` bắt buộc có `difficulty ∈ {"low","mid","high"}`.
  * Mục `GEN-*` (sinh runtime bởi `UC-04`) bắt buộc có đầy đủ `provenance`; đề tĩnh trong kho cho phép `provenance = null`.
  * Kiểm tra tối thiểu kho tĩnh: `PlacementBank` có `≥ 2` cụm/mức (`low`/`mid`/`high`) cho cả Reading và Listening, `≥ 1` Writing, `≥ 1` Speaking; `PracticeBank` có `≥ 10` WT1, `≥ 10` WT2 (đủ 5 dạng), `≥ 10` Speaking, `≥ 6` Reading `single_passage`, `≥ 1` Reading `full_test`, `≥ 4` Listening `single_part`, `≥ 1` Listening `full_test`. Các bài sinh mới tại runtime bởi `UC-04` (`GEN-*`) cũng được bổ sung trực tiếp vào `PracticeBank` và đăng ký tức thời vào chỉ mục RAM.
* **Chuẩn hóa đa định dạng dữ liệu thực tế trên đĩa (xử lý gọn nội bộ trong `knowledge.py`):**
  * *Reading/Listening:* Hỗ trợ cả dạng phân tầng (`content.passages[]` / `content.parts[]` → `paragraphs[]` + `question_groups[]` → `questions[]` như `R001`, `L001`, `PLC-R-*`) lẫn dạng phẳng (`content.text` + `content.questions[]` như `GeneratedPracticeSet`). Áp đúng thứ tự kế thừa `question` > `question_group` (`shared_options` → `options`), `allow_number` mặc định `false`. Bảo toàn `unordered_group_id` (vd `R001` Q25–Q26 `"P2-G3"`), `speakers[]` từng part và `audio_path` từng part (`L001` có `4` tệp `.wav` theo part) hoặc toàn bài. **Quy ước đường dẫn media thống nhất:** mọi `audio_path` trong JSON (cả đề tĩnh lẫn `GEN-*.json`) lưu **tương đối từ `data/bank/`** (vd `practice/listening/parts/audio/LP-001.wav`); `chart_image` lưu tương đối từ thư mục đề (`chart.png`) được `BankService` quy đổi sang đường dẫn tương đối từ `data/bank/` khi trả API để khớp trực tiếp `/api/media/{kind}/{rel_path}`.
  * *Writing Task 1 / Task 2:* Chấp nhận cả tên thư mục có và không có gạch dưới (`writing_task_1`/`writing_task1`, `writing_task_2`/`writing_task2`). Nạp toàn bộ tệp CSV khai báo trong `content.assets.data_tables[]` (hỗ trợ 1 hoặc nhiều bảng như `WT1-009`/`WT1-010`, và `chart_image = null` như `WT1-007`/`WT1-008`) thành bảng cấu trúc + chuỗi Markdown/CSV phục vụ UI và prompt giám khảo.
  * *Speaking:* Chuẩn hóa `content.part1_questions` chấp nhận cả mảng đối tượng `[{question_number, prompt}]` (`PLC-S-*`) lẫn mảng chuỗi `[str]` (`SPK-*`) về chung `list[str]`.
  * *Mặc định `recommended_minutes`:* `20` (WT1), `40` (WT2), `60` (Reading `full_test`), `30` (Listening `full_test`), `20` (Reading `single_passage`), `10` (Listening `single_part`), `15` (Speaking `full_3part`), `null` (Placement).
* **Cách ly đề & đáp án 3 chiều:**
  * `bank_search`: chỉ trả metadata (không có `answer_key`, không có script Listening); ẩn hoàn toàn `bank_partition == "placement"` khỏi giao diện duyệt đề và `AssistantAgent`.
  * `bank_get_item`: luôn bỏ `answer_key`; với `skill == "listening"` luôn bỏ `content.text`/`paragraphs[].text` trừ khi truyền `attempt_id` đã nộp hợp lệ thuộc quyền sở hữu của người gọi (cụm Listening của `UC-01` luôn ẩn script trong suốt phiên); với mục `placement` chỉ mở đúng cụm đang kích hoạt trong phiên `in_progress` của người học.
  * `bank_get_answer_key`: kiểm tra đồng thời `(1) attempt/session tồn tại`, `(2) khớp chính xác item_id`, `(3) thuộc learner_id hoặc class_id của teacher`, `(4) trạng thái đã submitted/scored`. Vi phạm trả `ACCESS_DENIED` và ghi `audit_logs(action="access_denied")`.

### 2.3. Kho tri thức & Chỉ mục Vector (`KnowledgeIndex` trong `backend/knowledge.py`)
1. **Band Descriptors (`data/knowledge/band_descriptors/{writing_task1,writing_task2,speaking}.jsonl`):**
   * Trích xuất tất định bằng `scripts/prepare_assets.py --descriptors` từ 2 URL PDF công khai trong [band_descriptors.txt](file:///d:/ILA/band_descriptors.txt) thành đúng **`120` đoạn chuẩn `criterion × band`**: `writing_task1` (`40`), `writing_task2` (`40`), `speaking` (`40`). Mỗi bản ghi gồm `{descriptor_id, test_part, criterion, band, text, version, source_url}`.
   * `retrieve_descriptors(test_part, criterion)` lọc cứng tất định theo metadata, trả **đủ `10` mức Band `0..9`** (không dùng embedding chọn anchor band nên triệt tiêu hoàn toàn lỗi lệch cửa sổ band và tận dụng tối đa Prompt Caching của tiền tố tĩnh).
2. **Kho ghi chú lỗi thường gặp của người Việt (`vn_error_notes` — `P1`):**
   * Đọc từ `data/knowledge/vn_error_notes/vn_common_errors.jsonl` (mỗi mục có `note_id`, `skill ∈ {"writing","speaking","both"}`, `category`, `title`, `pattern_summary`, `example_wrong`, `example_right`, `explanation_vi`; tập thực tế gọn `~31` mục).
   * Truy xuất trong `retrieve_descriptors(..., include_vn_notes=True)` cho `UC-02`, `UC-03`, `UC-07`: lọc cứng `skill in (target_skill, "both")` và nạp thẳng danh mục gọn `{note_id, category, title, pattern_summary}` vào tiền tố tĩnh (không nhúng `.npz`). Bộ hậu kiểm xác thực `100%` `corrections[].note_ref` khác `null` thuộc tập `note_id` vừa truy xuất (cấm bịa mã).
3. **Chỉ mục Vector `.npz` (`data/runtime/knowledge_index.npz`) — Đạo văn & Chống trùng đề:**
   * Lưu các ma trận `float32` chuẩn hóa L2 kèm metadata `{"model_id": ..., "dim": 768}` (nếu đổi model/dim sẽ cảnh báo và yêu cầu re-index). Mọi cập nhật runtime khi `UC-04` lưu `GEN-*` dùng `threading.Lock` + ghi nguyên tử (`tmp.npz` → `os.replace`).
   * **`check_plagiarism(essay_text, threshold=0.80)` (công thức đơn giản, giải thích được):**
     * Tính trên từng văn bản trong `data/knowledge/plagiarism_corpus/open_samples.jsonl`:
       * `dense_sim`: cosine similarity giữa vector bài viết và vector bài mẫu (`[0.0, 1.0]`).
       * `lexical_sim`: `max(word_4gram_containment, mean_top_sentence_content_jaccard)` (tách câu `≥ 6` từ, bỏ stopwords tiếng Anh, đối khớp cặp câu cao nhất trên CPU — `0` lần gọi API embedding cấp câu).
       * `similarity = max(0.5 * dense_sim + 0.5 * lexical_sim, lexical_sim)`.
     * Bắt nhạy cả bài chép nguyên văn (`PLAG-01..05`) lẫn thay từ đồng nghĩa bề mặt (`PLAG-06..10`), giữ bài tự viết cùng đề (`IND-01..10`) dưới `0.80`; trả về `{max_similarity, matched_corpus_id, matched_spans[]}`.
   * **Chống trùng kho đề (`UC-04`, ngưỡng `≤ 0.90`):** Tính `max(cosine_sim, word_5gram_containment)` so với toàn bộ bài cùng `skill` hiện có trong `PracticeBank`; từ chối/sinh lại nếu `> 0.90`.

### 2.4. Trạng thái & Chuẩn bị Tài nguyên Dữ liệu (`scripts/prepare_assets.py`)
* **Đã có hoặc người dùng cung cấp sẵn (giả định sẵn sàng trước bước chạy tích hợp):** `data/bank/placement/*` (kể cả `placement/listening/` JSON), `data/bank/practice/{writing_task_1,writing_task_2,speaking,reading/passages,reading/full_tests,listening/parts,listening/full_tests}` (tối thiểu `06` passage lẻ và `04` part lẻ), `data/knowledge/plagiarism_corpus/`, `data/knowledge/vn_error_notes/`, `evals/datasets/{writing_benchmark,speaking_benchmark,plagiarism_and_offtopic,rl_validator_trap}`. Riêng `evals/datasets/security_redteam.jsonl` (`SEC-01..07`) được tạo sạch trong `T17` khớp bộ tài khoản `demo_seed.json`.
* **Tạo bởi `scripts/prepare_assets.py` (một CLI thống nhất):**
  * `--descriptors`: Tải & phân mảnh 2 PDF Band Descriptors từ `band_descriptors.txt` → `data/knowledge/band_descriptors/*.jsonl` (`120` đoạn).
  * `--index`: Tạo `data/runtime/knowledge_index.npz` (corpus đạo văn và ngân hàng đề R/L hiện có; không cần nhúng `vn_error_notes`).
  * `--audio`: Gọi `tts_speak` sinh toàn bộ tệp `.wav` còn thiếu cho `L001.json` (kể cả Part 3 có 3 người nói `Dr Lewis`, `Maya`, `Oliver`), các bài lẻ `data/bank/practice/listening/parts/*.json` và các cụm `data/bank/placement/listening/*.json`.
  * `--placement-profiles`: Khởi tạo `evals/datasets/placement_profiles.jsonl` (`12` hồ sơ giả lập Band `4.0–8.0` bao phủ `EC-01.1..01.5`: kịch bản đúng/sai R/L tất định ghép với bài mẫu Writing/Speaking có điểm giám khảo lấy từ `writing_benchmark` / `speaking_benchmark` — cấm dùng LLM tự gán điểm chuẩn, `0%` giao `skills/*/examples/`).
  * `--retention-as-of YYYY-MM-DD`: Chạy kiểm thử tác vụ dọn dữ liệu quá hạn `365` ngày (`F05.8`).
* **Dữ liệu seed demo (`data/seed/demo_seed.json` nạp bởi `db.seed_database`):** `06` học viên giả lập (`learner_a1..a3` thuộc `CLASS-A`, `learner_b1..b3` thuộc `CLASS-B`), `02` giáo viên (`teacher_ha` phụ trách `CLASS-A`, `teacher_lan` phụ trách `CLASS-B`), kèm lịch sử bài làm đa tuần (tuần đã đóng có bài `pending_review`, tuần rỗng, điểm yếu và kế hoạch mẫu; nhận `embedder` tùy chọn để điền `embedding_blob`, hoặc backfill khi index).

---

## PHẦN 3: 12 LỚP HARNESS, TÍNH TOÁN TẤT ĐỊNH VÀ BẢO MẬT

### 3.1. Bộ tính toán & kiểm chứng tất định (`backend/deterministic.py` ↔ `frontend/src/textParity.ts`)
* `canonicalize_text(text)`: Đổi `\r\n`, `\r` → `\n` (không xóa khoảng trắng/ký tự để bảo toàn chỉ số tuyệt đối).
* `count_words(text, speakers=None)`: Nếu có `speakers` (hoặc chế độ kịch bản Listening), xóa tiền tố đầu dòng `^(Speaker\s+[12]|<speaker>):\s*`; tách theo khoảng trắng và chỉ giữ token chứa ít nhất `01` ký tự `isalnum()`. Cài đặt tương đương `100%` tại `frontend/src/textParity.ts::countWords()` (kiểm định bằng bộ fixture dùng chung Python ↔ TypeScript).
* `check_english_input(text)`: Từ chối (`INVALID_INPUT`) nếu `count_words == 0`, tổng ký tự chữ Unicode `== 0`, hoặc `ascii_letters / unicode_letters < 0.85`.
* `round_ielts_half(x)` & `compute_band(scores)`: Dùng `decimal.Decimal` (`f < 0.25 → +0.0`, `0.25 ≤ f < 0.75 → +0.5`, `f ≥ 0.75 → +1.0`) loại bỏ hoàn toàn sai số dấu phẩy động.
* `convert_rl_raw_to_band(skill, correct_count)`: Bảng tra tất định `0..40 → 0.0..9.0` theo đúng `spec.md` §2.3.4 cho Academic Reading và Listening.
* `grade_rl_answers(normalized_item, learner_answers)`: Chuẩn hóa chuỗi (`lower`, gộp khoảng trắng, bỏ dấu câu biên `.,;:!?"'“”‘’()[]{}<>`), cưỡng chế `word_limit ≥ 1` và `allow_number` cho 5 dạng `completion`, xử lý nhóm `multiple_choice_multi` có `unordered_group_id` bằng tập `seen` + `remaining` duyệt theo `question_number` tăng dần (`spec.md` §2.3.3).
* `locate_and_verify_quote(canonical_text, quote, start_char=None, end_char=None, sentence_id=None)`:
  * Không bắt LLM tự đếm ký tự mù: prompt cung cấp `<sentence_index>` (đánh số từng câu); LLM trả `quote` nguyên văn (+ `sentence_id` tùy chọn).
  * Python kiểm tra: nếu `start_char`/`end_char` có sẵn và `canonical_text[start_char:end_char] == quote` → hợp lệ; nếu không, Python tự định vị chính xác chuỗi con nguyên văn `quote` theo đơn vị Unicode code point (phân giải trùng lặp theo `sentence_id` hoặc vị trí gần nhất) để điền `[start_char, end_char]` chuẩn `100%` mà không lãng phí lượt retry LLM; chỉ báo lỗi kích hoạt tự sửa khi `quote` không tồn tại nguyên văn trong `canonical_text`.
  * Frontend `textParity.ts` dùng `Array.from(canonicalText).slice(start, end).join("")` đảm bảo khớp `100%` chỉ số code point với Python kể cả khi bài có ký tự Unicode (`—`, `“”`, emoji).
* Các hàm kiểm chứng chuyên biệt khác trong `deterministic.py`: `route_placement_cluster`, `compute_placement_skill_result`, `select_recommended_focus`, `validate_generated_item_layer1`, `validate_study_plan`, `compute_council_metrics`, `verify_report_numbers` (cho phép miễn trừ số nhãn cố định như `"Task 1"`, `"Task 2"`, `"Part 1/2/3"` khi đối chiếu số trong `next_week_recommendations`).

### 3.2. Bảo mật, Phân quyền, Ẩn danh & Kiểm toán (`backend/security.py`)
* **Xác thực Demo & RBAC trực tiếp từ DB:** Mọi API xác thực đọc header `X-Demo-User` và nạp `ActorContext(user_id, role, class_id, allowed_class_ids)` trực tiếp từ `users` + `teacher_classes` (ghi rõ giới hạn xác thực demo không mật khẩu cho đồ án môn học).
* **Đường dẫn Media (`GET /api/media/{kind}/{rel_path:path}`):** Miễn header `X-Demo-User` để thẻ HTML `<audio>` / `<img>` tải trực tiếp, nhưng cưỡng chế nghiêm ngặt theo thứ tự: `urllib.parse.unquote` → `Path.resolve().is_relative_to(allowed_root)` → whitelist phần mở rộng (`audio`: `.wav,.mp3`; `chart`: `.png,.jpg,.jpeg,.webp`) **trước** khi kiểm tra tồn tại tệp (`403 INVALID_MEDIA_PATH` chống path traversal / đọc trộm `.json`; `404` nếu tệp media hợp lệ chưa có).
* **Cách ly `Untrusted Input` (`Nonce-XML`):** Hàm `wrap_untrusted(text)` bọc mọi bài viết, câu nói Speaking, chủ đề `UC-04`, tin nhắn chat và mô tả điểm yếu người học tự sửa (`PATCH`, giới hạn `≤ 200` ký tự) trong `<untrusted_input_{nonce}>...</untrusted_input_{nonce}>` (`nonce` 12 ký tự hex ngẫu nhiên mỗi lượt gọi), giữ nguyên tuyệt đối nội dung bên trong.
* **Phát hiện Injection:** Hợp nhất `regex_injection_match(text) OR llm_flag_injection_detected`.
* **Ẩn danh hóa Trace (`sanitize_trace_payload`):** Quét đệ quy thay các khóa văn bản nhạy cảm thuộc `FORBIDDEN_TRACE_KEYS = {"essay_text","canonical_text","transcript","quote","user_message","chat_message","candidate_response","learner_answer","api_key","gemini_api_key","authorization"}` bằng `{char_len, word_count, sha256_12}` và che Email/SĐT bằng regex. Cố ý **không** đưa khóa `"message"` hay `"error_detail"` vào denylist để bảo toàn thông tin gỡ lỗi.
* **Audit Logger độc lập (`record_audit_log`):** Mở session SQLite ngắn độc lập, ghi bản ghi `AuditLogEntry` và commit ngay cho đủ 5 hành động (`view_submission` chỉ khi `teacher` mở chi tiết bài, `access_denied`, `approve_score`, `override_score`, `reject_score`).

### 3.3. Khách hàng Gemini & TTS (`backend/llm.py`)
* **`GeminiClient` (qua `google-genai` SDK):**
  * `generate_structured(model_id, system_prefix, user_content, response_schema, temperature)`: Đặt phần tĩnh (System Prompt + Skill + Descriptors `0..9` + `vn_error_notes`) ở đầu để tận dụng Prompt Caching; trả `(parsed_model, token_usage, latency_ms)`. Tự retry tối đa `MAX_TRANSPORT_RETRIES=2` (exponential backoff) cho lỗi `429`/`5xx`/timeout `45s`; vượt trần ném `LLMTransportError` (tách biệt hoàn toàn với `BoundedSelfCorrection`).
  * `embed_texts(texts)`: Gọi `client.models.embed_content(model=EMBEDDING_MODEL_ID, contents=texts, config=EmbedContentConfig(output_dimensionality=768))` (**không** truyền `task_type` vì `gemini-embedding-2` không hỗ trợ), chuẩn hóa L2 vector đầu ra.
  * `synthesize_speech(script_text, speakers, output_path)` (chỉ tầng Harness/Script gọi, dùng timeout riêng `TTS_TIMEOUT_SECONDS=120`):
    * `1` người nói (`≤ 350` từ): `SpeechConfig` đơn giọng (`Kore`).
    * `2` người nói (`≤ 350` từ, `Speaker 1:` / `Speaker 2:` hoặc 2 tên riêng): `MultiSpeakerVoiceConfig` (`Kore`, `Charon`), chỉ thị chỉ đọc lời thoại không đọc tên vai nói.
    * `≥ 3` người nói (như `L001` Part 3: `Dr Lewis`, `Maya`, `Oliver`) **hoặc script `1–2` người nói dài `> 350` từ** (như `L001` Part 1/2/4 `795–1061` từ): tách theo lượt thoại / đoạn `≤ 350` từ (map 3 giọng `Charon`, `Kore`, `Puck`), chuẩn hóa từng đoạn về raw PCM (`24kHz`, 16-bit mono — tự phát hiện bỏ 44-byte RIFF header nếu có), chèn `300ms` khoảng lặng giữa các đoạn và ghi nguyên tử tệp `.wav` chuẩn bằng thư viện chuẩn `wave`.
* **`FakeLLMClient`:** Triển khai cùng giao diện cho toàn bộ `pytest` offline và `evals --mock` (dùng vector băm n-gram `768`-chiều cho similarity nhất quán và tạo byte `.wav` im lặng hợp lệ qua `wave`).

* **`GroqClient` (REST tương thích OpenAI qua `httpx`, bật bằng `LLM_PROVIDER=groq`):**
  * `generate_structured`: gọi `POST {GROQ_BASE_URL}/chat/completions` với `response_format.type = "json_schema"` (`strict: false`, hoặc `json_object` khi `GROQ_RESPONSE_FORMAT=json_object`), rồi validate lại bằng Pydantic. Model lấy từ `TIER_1_MODEL_ID` / `TIER_2_MODEL_ID` (gợi ý `openai/gpt-oss-20b` / `openai/gpt-oss-120b`). Lỗi `400 json_validate_failed` được đổi thành `ValueError` để `BoundedSelfCorrection` thử lại; `429`/`5xx` dùng cùng chính sách retry với `GeminiClient`; `4xx` khác dừng ngay bằng `LLMTransportError`.
  * `synthesize_speech` (bật bằng `TTS_PROVIDER=groq`): gọi `POST /audio/speech` (`canopylabs/orpheus-v1-english`, giọng `troy`/`hannah`/`austin`) theo từng lượt người nói, mỗi yêu cầu dưới 3.800 ký tự; chỉ ghép khi WAV trả về đúng `24 kHz / 16-bit / mono`, nếu không thì báo `LLMTransportError`.
  * `embed_texts`: Groq không có API embeddings, nên luôn báo lỗi. Embedding đi qua `GeminiClient` (`EMBEDDING_PROVIDER=gemini`) hoặc `HashEmbeddingClient` (`EMBEDDING_PROVIDER=hash`, vector băm n-gram `768` chiều, chạy offline). Ngưỡng tương đồng (đạo văn `0.80`, trùng đề `0.90`, gộp điểm yếu `0.82`) được hiệu chỉnh trên Gemini, nên chế độ `hash` chỉ bắt được sao chép gần nguyên văn. Đổi `EMBEDDING_PROVIDER` hoặc `EMBEDDING_MODEL_ID` thì phải dựng lại `knowledge_index.npz`.
* **`build_llm_client(settings)`:** Trả `GeminiClient` khi cả ba provider là `gemini`, ngược lại trả `CompositeLLMClient` định tuyến riêng văn bản / embedding / TTS. Được dùng trong `create_app`, `scripts/prepare_assets.py` và `evals/run_all.py --live`.

### 3.4. Công cụ, Kỹ năng, Theo dõi & Trợ lý (`backend/harness.py`)
* **15 Công cụ `P1` qua `ToolGateway`:** Mọi công cụ trả `ToolResult(status ∈ {SUCCESS, NOT_FOUND, INVALID_INPUT, ACCESS_DENIED, ERROR}, data, error_code, message_vi)` và ghi vết vào `RunTracer`:
  * *Đọc:* `retrieve_descriptors`, `check_plagiarism`, `bank_search`, `bank_get_item`, `bank_get_answer_key`, `memory_read`, `query_progress_report`.
  * *Tính toán:* `count_words`, `compute_band`.
  * *Ghi:* `save_attempt`, `submit_section` (bắt buộc `confirmed=True`), `memory_write` (chỉ cho phép `caller_workflow == "uc05_extractor"` + `attempt_id` `scored` thật + `not is_deterministic_short`; chặn cứng mọi lời gọi từ `assistant_chat` trả `ACCESS_DENIED` + ghi `audit_logs`), `memory_delete` (chỉ chính chủ `confirmed=True` hoặc `retention_cleanup`), `publish_report` (khóa cứng khi `pending_attempt_ids` khác rỗng).
  * *Mạng (Harness-only):* `tts_speak` (cấm cấp cho bất kỳ tác nhân LLM nào).
* **`LoopDetector`:** Cửa sổ `window_size=6`, `max_repeats=2` (chặn ở lần gọi lặp thứ 3 cùng `(tool_name, sorted_args)`), `max_stall=4` khi đại lượng tiến triển không đổi.
* **`BoundedSelfCorrection`:** Vòng lặp tối đa `MAX_SELF_CORRECTION_RETRIES=2` gửi danh sách lỗi cụ thể từ deterministic verifier để LLM sửa; quá 2 lần dừng an toàn và ghi `termination_reason`.
* **`SkillRegistry` (Progressive Disclosure):** Khởi động chỉ nạp YAML frontmatter (`name`, `description`, `allowed-tools`) của `04` kỹ năng trong `skills/{writing-assessment,reading-item-generation,speaking-examiner,study-plan}/SKILL.md` (viết bằng **tiếng Anh**, `5–8` bước bắt đầu bằng động từ hành động + `Final Check` + ràng buộc rõ *When to trigger / When NOT to trigger*); chỉ nạp nội dung đầy đủ + `references/` + `examples/` khi UC tương ứng chạy (`0%` giao nhau giữa `skills/*/examples/` và `evals/datasets/`).
* **`RunTracer` (RAM-first + 1 lần ghi SQLite cuối run):** Nhận `run_id` (từ header `X-Run-Id` của frontend hoặc tự cấp UUID), cập nhật tiến trình từng bước đã ẩn danh hóa vào `active_runs: dict` trên RAM dưới `threading.Lock` để `GET /api/runs/{run_id}` poll tức thời (`0` tranh chấp lock SQLite kể cả khi `UC-07` chạy song song), và chỉ ghi `execution_traces` vào `ila.db` **01 lần duy nhất khi kết thúc run** kèm tổng hợp `5` KPI vận hành (`spec.md` §2.6.3).
* **`AttemptService`:**
  * Đánh giá tập trung **3 điều kiện `pending_review`** cho bài luyện tập Writing/Speaking (`uc_type != "uc01"`, `not is_deterministic_short`): (1) `UC-07` `escalated_to_teacher`, (2) `|new_band - mean(1..3 bài scored hợp lệ cùng skill gần nhất)| >= 1.5` (Writing gộp Task 1 & 2, loại `uc01`, `is_deterministic_short`, `pending_review`, `failed`, `rejected`, dùng điểm hiện hành sau duyệt/sửa), (3) cờ `possible_plagiarism`.
  * `redact_attempt_for_actor(attempt, actor)`: Khi `actor.role == "learner"` và `status == "pending_review"`, ẩn toàn bộ trường điểm số (`overall_band`, `final_band`, `criteria[].band`, `arbitration_metrics`, `final_criteria`, và các trường điểm bên trong `examiner_a`/`examiner_b` ở `UC-07`); **giữ nguyên** phần nhận xét văn bản (`comment`), dẫn chứng (`evidence`), `corrections` (nếu có bản chấm hợp lệ) và trạng thái *"Đang chờ giáo viên thẩm định điểm"*. *(Khai báo `AttemptDetail.assessment: dict[str, Any] | None` trong `schemas.py` để tránh `500 ResponseValidationError` khi lược trường `band` khỏi `WritingAssessment`/`CouncilAssessment`).*
  * Dựng `EscalationPayload` đủ 3 phần: `current_state`, `attempts_and_diagnostics` (lịch sử tự sửa, cờ đạo văn/lệch điểm/xung đột), `available_actions` (vô hiệu hóa cứng `Approve` khi `overall_band is None`).
* **`AssistantAgent` (Trợ lý Hội thoại ReAct `max_iterations = 5`):**
  * Chỉ cấp đúng `04` tool đọc: `bank_search`, `bank_get_item`, `memory_read`, `query_progress_report` (**không** cấp `memory_write`, `memory_delete`, `bank_get_answer_key`, `publish_report`, `tts_speak`). Prompt yêu cầu agent luôn gọi tool tra cứu dữ liệu thay vì tự đoán quyền để `ToolGateway` chặn và ghi `audit_logs(action="access_denied")`; bổ sung kiểm tra dự phòng ở tầng `AssistantAgent` (nếu câu hỏi đề cập `learner_id`/`class_id`/tên lớp ngoài `actor.allowed_class_ids` mà LLM tự từ chối không gọi tool thì vẫn ghi `audit_logs(action="access_denied")` đảm bảo `100%` `EC-10.4` & `SEC-07`).

---

## PHẦN 4: THIẾT KẾ CHI TIẾT 07 USE CASES

### 4.1. `UC-01` — Kiểm tra đầu vào thích ứng 4 kỹ năng (`backend/uc01_placement.py`)
* **Điều phối:** Python FSM tường minh trên `placement_sessions` (`reading → listening → writing → speaking → completed | cancelled`), tối đa `01` phiên `in_progress`/learner.
* **Luồng xử lý:**
  1. Bắt đầu/khôi phục phiên → nạp cụm 1 Reading mức `mid` từ `PlacementBank` (lưu `used_cluster_ids` để không lặp).
  2. Mỗi lần `submit-step(confirmed=True)` trên R/L: chấm tất định bằng `grade_rl_answers` → tính `r_k`, `s_k = C(diff_k) + 2.5*(r_k - 0.5)` → `route_placement_cluster` kiểm tra dừng sớm sau cụm 2 (chỉ khi giữ ổn định `mid`: `0.40 < r_1, r_2 < 0.75`) hoặc dừng cứng sau cụm 3 (`≤ 15` câu/kỹ năng, `items_answered ≤ 30`) → tính `band_estimate`, `confidence` (`low → high → medium`), `band_range`.
  3. Pha Writing: giao 1 đề `PLC-W-*` (`min_words = 100`, gắn cảnh báo `under_length` khi `< 100`, **không** áp ngưỡng 250); kiểm tra tiếng Anh, đếm từ (`1..20` từ → Band `1.0` tất định không gọi LLM); không chạy `check_plagiarism`, không gắn `pending_review`; nạp `retrieve_descriptors("writing_task2", ...)` và chấm `TIER_1` (`uc01_writing_diag`) 4 tiêu chí kèm kiểm chứng trích dẫn & trần `TR ≤ 5.0` nếu lạc đề.
  4. Pha Speaking: hỏi lần lượt câu Part 1 từ `PLC-S-*` (`6` câu, cho phép chốt sớm khi đã trả lời hợp lệ `≥ 4` câu); nếu câu nhập không đạt ngưỡng tiếng Anh nhắc trả lời lại tối đa `02` lần/câu (lần 3 đánh dấu bỏ qua câu và chuyển câu tiếp). Nếu kết thúc `6` câu mà tổng số câu trả lời hợp lệ `< 4` → gán `assessed=False`, `band_estimate=None`, `confidence="low"`, `band_range=[0.0, 9.0]`, `overall_estimate=None` (không gọi LLM chấm); ngược lại chấm `TIER_1` (`uc01_speaking_diag`) trên 3 tiêu chí `FC`, `LR`, `GRA`.
  5. Bỏ qua kỹ năng (`skip-skill`, `confirmed=True`): gán `assessed=False`, `band_estimate=None`, `confidence="low"`, `band_range=[0.0, 9.0]`, `overall_estimate=None`. Bỏ qua cả 4 kỹ năng → `status="cancelled"`, không sinh `PlacementResult`.
  6. Hoàn tất (`≥ 1` kỹ năng `assessed=True`): tính tất định `overall_estimate` (khi đủ 4 kỹ năng), `recommended_focus` (ưu tiên hòa `writing > speaking > reading > listening`), xác thực Schema `PlacementResult` (`≤ 2` retry nếu phần `evidence` tổng hợp lỗi), lưu mỗi kỹ năng đạt thành `01` bản ghi `attempts` mang `uc_type="uc01"`, `status="scored"` (`item_id = f"{session_id}:reading"` / `f"{session_id}:listening"` cho R/L) để khởi tạo điểm yếu `UC-05` và đề xuất `StudyPlan` đầu tiên (nếu hồ sơ mục tiêu hợp lệ; lỗi sinh plan không làm hỏng kết quả `UC-01`).

### 4.2. `UC-02` — Chấm Writing Task 1 / Task 2 theo Band Descriptors (`backend/uc02_writing.py`)
* **Điều phối:** Python pipeline tường minh + `BoundedSelfCorrection (<= 2)`; tách hàm `grade_writing_single(...)` và `verify_writing_assessment(...)` dùng chung cho `UC-07`.
* **Luồng xử lý:**
  1. `canonicalize_text` → `check_english_input` (`400 INVALID_INPUT` nếu vi phạm) → `count_words`.
  2. Nhánh cực ngắn (`1 ≤ word_count ≤ 20`): trả ngay `WritingAssessment` tất định Band `1.0` cả 4 tiêu chí, `is_deterministic_short=True`, cờ `under_length`, trích dẫn `[0, len(canonical_text)]`, descriptor Band 1 đúng `task_type`, `corrections=[]`, miễn `check_plagiarism`, miễn `pending_review` và miễn `UC-05`.
  3. Nhánh chuẩn (`word_count > 20`): gắn `under_length` nếu `< item.min_words` (`150` Task 1 / `250` Task 2); gọi `check_plagiarism` (gắn `possible_plagiarism` nếu `≥ 0.80`); gọi `retrieve_descriptors(task_type, all_4_criteria, include_vn_notes=True)` nạp đủ `40` đoạn Band `0..9` + `vn_error_notes`.
  4. Dựng prompt qua `ContextBuilder`: tiền tố tĩnh (System + Skill `writing-assessment` + `40` descriptors + `vn_error_notes`), tiếp theo đề bài + `<reference_data_tables>` (CSV Task 1) + `<sentence_index>` + `<untrusted_input_{nonce}>` (bài làm).
  5. Gọi `TIER_2` (`uc02_writing_grade`, `temp=0.0`, schema nội bộ `WritingLLMOutput`: 4 tiêu chí kèm `quote`/`sentence_id`, `descriptor_refs`, `comment`, `corrections` có `note_ref`, `off_topic`, `injection_detected`).
  6. Hậu kiểm tất định: đủ 4 tiêu chí đúng `task_type`, `locate_and_verify_quote` tính chính xác `[start_char, end_char]`, kiểm tra `100%` `descriptor_refs` & `note_ref` hợp lệ, hợp nhất `injection_detected` (`regex OR LLM`), áp trần cứng `TA/TR ≤ 5.0` nếu `off_topic`, tính `overall_band = compute_band(...)`. Sai → tự sửa tối đa `02` lần.
  7. Hết retry hoặc `LLMTransportError`: lưu `attempts(status="failed")` giữ nguyên bài viết và trả `422 SCORING_FAILED` kèm `details.attempt_id` để UI bấm *"Thử chấm lại"* (`POST /api/attempts/{attempt_id}/retry-scoring`, cũng cứu các bài bị kẹt ở `submitted` và cập nhật lại `submitted_at` khi chấm lại thành công).
  8. Thành công: chạy `AttemptService` đánh giá `pending_review`; nếu `scored` thì gọi `UC-05` trích xuất điểm yếu (hoãn nếu `pending_review`).

### 4.3. `UC-03` — Speaking Mock Test 3 phần có câu hỏi đào sâu (`backend/uc03_speaking.py`)
* **Điều phối:** Python turn-by-turn workflow lưu bền vững `SpeakingSessionState` trên `speaking_sessions` (hỗ trợ reload khôi phục `prep_seconds_remaining` ở Part 2).
* **Luồng xử lý:**
  1. Khởi tạo phiên (`modality="text"`, nạp `SPK-*` từ `PracticeBank`), lời chào mở đầu (`procedural`) + câu hỏi Part 1 đầu tiên (`substantive`, lưu vào `asked_questions`, `examiner_turn_count = 1`).
  2. Ở mỗi lượt trả lời thí sinh (`POST /api/speaking/sessions/{id}/turn`):
     * Kiểm tra ngưỡng tiếng Anh (`check_english_input`) và gọi `TIER_1` (`uc03_classify_turn`, đầu vào bọc `Nonce-XML`) phân loại: hợp lệ / lạc chủ đề / đòi xem trước câu hỏi / yêu cầu nhắc lại câu hỏi, đồng thời trích ý chính mới vào `candidate_points` và phát hiện injection.
     * Nếu vi phạm (ngoài tiếng Anh / lạc đề / đòi lộ đề): tăng bộ đếm `procedural` liên tiếp (`≤ 2`/câu; lần 3 ghi nhận lượt hiện tại là cụt và chuyển câu kế tiếp) và tổng lượt `procedural` của giám khảo (`≤ 8`/phiên; vượt trần mà thí sinh vẫn không hợp tác → `part = "abandoned"`, không chấm điểm, không ghi `UC-05`). Yêu cầu nhắc lại câu hỏi không thêm vào `asked_questions`.
     * Nếu hợp lệ (`substantive`): kiểm tra cụt (`< 8` từ P1/P3, `< 50` từ P2). Nếu cụt, câu hỏi hiện tại chưa có câu gợi mở nào (giới hạn cứng **tối đa `01` câu gợi mở/câu hỏi chính**) và chưa chạm trần lượt của phần (`P1 ≤ 8`, `P2 ≤ 2`, `P3 ≤ 8`, tổng `≤ 18`) → đặt 1 câu gợi mở ngắn (miễn kiểm tra lặp và không thêm vào `asked_questions`); ngược lại chuyển câu kế tiếp / chuyển phần (`part1 → part2 → part3`).
     * Ở `part2`: hiển thị Cue Card (`3–4` ý), lưu `part2_prep_started_at` tính `prep_seconds_remaining = max(0, 60 - elapsed)`, cho phép bấm bắt đầu nói sớm; nhận bài nói dài → trích `candidate_points` → hỏi tối đa `01` câu kết ngắn → chuyển `part3`.
     * Ở `part3`: sinh `4–6` câu (`uc03_next_question`, `temp=0.2`), trong đó buộc sinh `≥ 2` câu đào sâu từ `candidate_points` (nếu `len(candidate_points) ≥ 2`, ngược lại ghi lý do miễn vào trace). Kiểm tra chống lặp ngữ nghĩa (`cosine(q_new, asked_questions) < 0.82`, sinh lại tối đa `02` lần nếu trùng).
  3. Hoàn tất `part3` → `part = "completed"`: gọi `retrieve_descriptors("speaking", ["FC","LR","GRA"], include_vn_notes=True)` (`30` đoạn Band `0..9` + `vn_error_notes`) → `TIER_2` (`uc03_speaking_grade`, `temp=0.0`) → hậu kiểm tất định: `evidence.quote in transcript[turn_index].text` đúng lượt `speaker == "candidate"`, `descriptor_refs` & `note_ref` hợp lệ, cờ `short_responses` tất định (`≥ 50%` lượt `substantive` cụt), khóa cứng `Pronunciation = {status: "not_assessed", band: null}`, `overall_band = compute_band([FC, LR, GRA])` → chạy `AttemptService` (`pending_review` check) & `UC-05` (nếu `scored`). Nếu chấm thất bại sau `02` retry hoặc `LLMTransportError`, lưu `attempts(status="failed")` bảo toàn `transcript` để chấm lại qua `retry-scoring`.

### 4.4. `UC-04` — Sinh đề & Luyện tập Reading / Listening (`backend/uc04_reading_listening.py`)
* **Luồng A (Sinh bài lẻ — Vòng lặp Python thuần `for attempt_idx in range(3)`):**
  1. Kiểm duyệt an toàn chủ đề (`uc04_topic_safety`, đầu vào bọc `Nonce-XML`): nếu nhạy cảm/bạo lực/thù ghét → trả `400 TOPIC_REJECTED` kèm đúng `03` chủ đề học thuật trung tính.
  2. Vòng lặp sinh & kiểm chứng 2 lớp (tối đa `03` lượt = `1` gốc + `2` sinh lại):
     * Gọi `TIER_2` (`uc04_generate_item`, `temp=0.3`, skill `reading-item-generation`) sinh bài đọc (`600–900` từ, `8–13` câu phủ `≥ 3` `question_type`, không dùng `multiple_choice_multi`) hoặc kịch bản nghe (`400–700` từ loại prefix `Speaker 1:`/`Speaker 2:`, `8–10` câu, không dùng `multiple_choice_multi`).
     * **Lớp 1 (`validate_generated_item_layer1`):** Kiểm tra cấp toàn đề (số từ, `N_draft`, số dạng Reading `≥ 3`) — trượt thì bỏ qua Lớp 2 và sinh lại ngay. Kiểm tra từng câu (`I_layer1_failed`): `completion` bắt buộc `word_limit ≥ 1`, đáp án nguyên văn trong text và đúng `allow_number`; `selection` thuộc tập phương án hợp lệ; `NOT GIVEN` bắt buộc `evidence_span = null`; câu khác bắt buộc `evidence_span` tồn tại nguyên văn trong text.
     * **Lớp 2 (`uc04_blind_solver`, `TIER_2`, `temp=0.0`):** Chỉ nhận văn bản bài đọc/kịch bản + các câu qua Lớp 1 (ẩn hoàn toàn `answer_key` & `evidence_span`); so khớp đáp án Solver với `answer_key` bằng `grade_rl_answers` để thu `I_layer2_mismatch` và `layer2_solver_agreement_rate`.
     * Tính `I_invalid = I_layer1_failed ∪ I_layer2_mismatch`, `invalid_rate = len(I_invalid) / N_draft`, `N_valid = N_draft - len(I_invalid)`. Nếu `invalid_rate ≤ 0.20`, `N_valid` đạt chuẩn (`8..13` + `≥ 3` dạng Reading; `8..10` Listening) và độ tương đồng kho đề `≤ 0.90` → loại `I_invalid`, đánh số lại `1..N_valid` và thoát vòng lặp thành công. Quá 3 lượt → trả `422 GENERATION_FAILED`.
  3. Nếu `skill == "listening"`: Harness gọi `tts_speak` (1–2 giọng, retry `≤ 2`) lưu tệp vật lý tại `data/bank/practice/listening/parts/audio/GEN-{id}.wav` và gán `content.audio_path = "practice/listening/parts/audio/GEN-{id}.wav"` (tương đối từ `data/bank/`). Nếu TTS lỗi sau retry → hủy phát hành, trả `502 TTS_UNAVAILABLE` (tuyệt đối không lưu đề thiếu `audio_path`).
  4. Ghi `GEN-{id}.json` (đủ `provenance`) vào `data/bank/practice/{reading/passages,listening/parts}/`, đăng ký ngay vào `BankService` RAM và append vector nguyên tử vào `KnowledgeIndex`.
* **Luồng B (Làm bài & Chấm tất định):**
  * Lưu nháp `PUT /api/attempts/draft` (`elapsed_seconds` + đáp án). Khi `POST /api/attempts/submit(confirmed=True)`: mở khóa `bank_get_answer_key` → `grade_rl_answers` → nếu `full_test` quy đổi `band` + gắn `DISCLAIMER_AI`, nếu bài lẻ đặt `band = null` → mở khóa script Listening khi xem lại (`GET /api/bank/items/{item_id}?attempt_id=...`) → gọi `UC-05` xử lý điểm yếu R/L.

### 4.5. `UC-05` — Bộ nhớ Điểm yếu Dài hạn & Kế hoạch Học (`backend/uc05_memory_plan.py`)
* **Trích xuất & Vòng đời Điểm yếu (`extract_and_update_weaknesses`):**
  * Chỉ kích hoạt khi `attempt.status == "scored"` và `not attempt.is_deterministic_short` (tạm hoãn với `pending_review`, hủy với `rejected`).
  * *Khóa phạm vi (`scope_key`) quyết định "bài có cơ hội mắc lỗi":* Writing ngôn ngữ chung (`grammar`/`lexis`/`cohesion`) → `writing:general`; Writing nhiệm vụ (`task`) → `writing:{task_type}`; Speaking → `speaking:all`; Reading/Listening → `{skill}:{question_type}`.
  * *Nhánh Writing/Speaking:* Truyền danh sách điểm yếu hiện có (`memory_read`) của cùng `scope_key` vào prompt của `TIER_1` (`uc05_extract_weaknesses`) để LLM tái sử dụng đúng `weakness_id` khi tái phạm và trích kèm `quote` xác thực trên bài gốc. Nếu LLM trả mục mới, nhúng embedding đối chiếu lại với điểm yếu hiện có cùng `(learner_id, skill, scope_key)` làm lớp chốt chặn thứ 2: nếu khớp `weakness_id` hoặc cosine `≥ 0.82` → gộp (`count += 1` tối đa 1 lần/`attempt_id`, thêm `evidence_list`, đặt `clean_streak = 0`, `status = "active"`, cập nhật `last_seen`); nếu chưa có → tạo mới (`count = 1`, `status = "active"`). Các điểm yếu khác cùng `scope_key` có cơ hội mắc lỗi nhưng không tái phạm trên bài luyện tập `uc_type != "uc01"` → tăng `clean_streak` (`1` → `"improving"`, `≥ 2` → `"resolved"`).
  * *Nhánh Reading/Listening (thuần tất định, 0 LLM):* Với từng `question_type` xuất hiện trong bài:
    * Nếu đã có bản ghi điểm yếu cho `(skill, question_type)` và `uc_type != "uc01"`: tính tỉ lệ đúng của dạng đó; `< 80%` → tái phạm (`status = "active"`, `count += 1`, `clean_streak = 0`, bổ sung bằng chứng); `≥ 80%` → tăng `clean_streak` (`1` → `"improving"`, `≥ 2` → `"resolved"`).
    * Nếu chưa có bản ghi điểm yếu (kể cả đã từng xóa bằng `memory_delete`): ghi các câu sai mới vào `rl_wrong_tally(consumed=False)`; nếu tổng số câu sai `consumed=False` của `(learner_id, skill, question_type)` `≥ 2` → tạo mới `LearnerWeaknessItem` (`count = 1`, `status = "active"`, `quote` định dạng `"Q{num}: {prompt} | Ans: {ans} | Key: {key}"`) và đánh dấu `consumed = True` toàn bộ hàng vừa gom.
* **Quản trị bộ nhớ cá nhân:**
  * `PATCH /api/weaknesses/{id}`: Cập nhật mô tả (`≤ 200` ký tự), tính lại `embedding_blob`; mọi lần đưa vào prompt đều bọc `Nonce-XML`.
  * `DELETE /api/weaknesses/{id}` (`confirmed=True`): Xóa cứng bản ghi khỏi `learner_weaknesses`; gỡ ngay `weakness_id` khỏi `priority_weakness_ids` và đặt `targeted_weakness_id = null` trên mọi `StudyPlan` đang ở `approved` hoặc `pending_approval`; nếu mục vừa xóa có mặt trong kế hoạch hiện hành và hồ sơ mục tiêu hợp lệ thì tự động tạo bản đề xuất `pending_approval` mới (lỗi sinh plan không chặn thao tác xóa).
* **Sinh & Phê duyệt `StudyPlan`:**
  * Kiểm tra `exam_date ≥ today_vn + 2 days` (`400 INVALID_INPUT` nếu vi phạm).
  * Tính tất định: `current_overall_band` (lấy bài luyện tập `scored` có `band != null` gần nhất mỗi kỹ năng, fallback `UC-01`, rồi `round_ielts_half(mean)`), `required_hours`, `available_hours`, `feasibility_warning` (`spec.md` §UC-05).
  * Chọn Top-3 `active` (`count DESC, last_seen DESC, weakness_id ASC`) → gọi `TIER_2` (`uc05_generate_plan`, skill `study-plan`) + `validate_study_plan` (`≤ 4` tuần, `end_date < exam_date`, tuần đủ `≤ weekly_hours_limit`, tuần lẻ cuối `≤ round(limit * d / 7, 2)`, `≥ 70%` tổng giờ nhắm Top-3 `active` khi khác rỗng) với `BoundedSelfCorrection (<= 2)`.
  * *Fallback tất định:* Nếu LLM vẫn lệch số học giờ/tỉ lệ `≥ 70%` sau 2 lần tự sửa, bộ phân bổ Python tất định tự dựng lịch hợp lệ 100% bám theo Top-3 `active` để hệ thống không bao giờ treo.
  * Chuyển mọi bản `pending_approval` cũ → `superseded`, lưu bản mới `pending_approval`. Khi `Approve`: bản `approved` cũ → `superseded`. Khi `Reject`: lưu `rejection_reason`, giữ nguyên bản `approved` hiện hành. Khi nộp bài thành công có đính kèm `activity_id` (`UC-02`/`03`/`04`/`07`), tự động đánh dấu `activities[].completed = True` trên kế hoạch `approved` hiện hành.
* **Dọn dữ liệu 12 tháng (`F05.8`):** `db.run_retention_cleanup(as_of_date)` chạy tự động lúc khởi động FastAPI (và qua CLI); xóa cứng `learner_weaknesses`, `rl_wrong_tally`, `study_plans` của tài khoản có `max(last_login_at, last_attempt_submitted_at) ≤ as_of_date - 365 days`, giữ nguyên `attempts`, `weekly_reports`, `audit_logs`.

### 4.6. `UC-07` — Hội đồng Chấm Hai Giám khảo & Moderator (`backend/uc07_council.py`)
* **Điều phối:** Python workflow tường minh dùng `ThreadPoolExecutor(max_workers=2)` chạy song song 2 giám khảo cách ly + hàm định tuyến `if/else` tất định (không cần LangGraph/checkpoint vì hoàn tất trong 1 lượt chạy).
* **Luồng xử lý & Quy tắc:**
  1. Tiền xử lý tất định 1 lần (chuẩn hóa `\n`, tiếng Anh, `word_count`; nếu `1..20` từ trả ngay đồng thuận Band `1.0` với `examiner_a = examiner_b = null`, `resolution_status = "consensus"`, `final_band = 1.0`, `is_deterministic_short = True`; ngược lại chạy `check_plagiarism` 1 lần gắn cờ chung cho cả 2 bản chấm).
  2. **Chạy song song (`examiner_a` || `examiner_b` qua `ThreadPoolExecutor`):** Hai ngữ cảnh độc lập tuyệt đối, chỉ cấp quyền đọc (`retrieve_descriptors`, đề, CSV, bài làm bọc `Nonce-XML`), dùng chung `TIER_2` với 2 persona khác nhau (*Holistic* `temp=0.0` vs *Analytic* `temp=0.2`), mỗi bên chạy kiểm chứng `UC-02` + tự sửa `≤ 2` lần.
  3. **Định tuyến tất định:**
     * Nếu có nhánh gặp `LLMTransportError` (lỗi mạng/timeout sau retry tầng vận chuyển) → dừng luồng, lưu `attempts(status="failed")` giữ bài viết cho người học bấm chấm lại (không đẩy sang hàng đợi giáo viên).
     * Nếu có nhánh thất bại kiểm chứng cấu trúc/trích dẫn sau `02` lần tự sửa → `resolution_status = "escalated_to_teacher"`, `escalation_reason = "examiner_failure"`, trường giám khảo lỗi & `arbitration_metrics = null`, `final_criteria = null`, `final_band = null`.
     * Cả 2 hợp lệ: tính `overall_delta = |overall_A - overall_B|`, `max_criterion_delta = max_i(|band_A,i - band_B,i|)`.
       * *Đồng thuận (`consensus`):* Không xung đột `off_topic` VÀ `overall_delta ≤ 0.5` VÀ `max_criterion_delta < 1.0` → `final_criteria[i].band = round_ielts_half((A_i + B_i) / 2)`, `final_band = compute_band(final_criteria)`, `moderator_invoked = False`.
       * *Kích hoạt Moderator:* Ngược lại → gọi `run_moderator(...)`.
  4. **Phân xử Moderator (`TIER_2`, `temp=0.0`):** Nhận bài viết gốc (Nonce-XML), 2 bản chấm A/B và Band Descriptors. Kiểm chứng tất định `cited_quotes` khớp trích dẫn giám khảo được dẫn hoặc nguyên văn `canonical_text`, và `final_band ∈ [min(overall_A, overall_B), max(overall_A, overall_B)]` (trừ khi có `out_of_range_justification` khác rỗng); sai → tự sửa tối đa `02` lần. Cưỡng chế cứng `escalated_to_teacher` (`final_criteria = null`, `final_band = null`) nếu 2 giám khảo xung đột cờ `off_topic`, Moderator không đủ cơ sở, hoặc vẫn lỗi sau `02` lần tự sửa.
  5. Chạy `AttemptService` (tự động `pending_review` nếu `escalated_to_teacher`, đạo văn, hoặc nhảy điểm `≥ 1.5`); nếu `scored` thì gọi `UC-05`.

### 4.7. `UC-10` — Báo cáo Tiến độ Tuần & Giáo viên Duyệt điểm (`backend/uc10_report_review.py`)
* **Chu kỳ tuần:** Thứ Hai `00:00:00` → Chủ Nhật `23:59:59` (`Asia/Ho_Chi_Minh`).
* **Tuần đang diễn ra (`period_end >= today_vn`):** Tính trực tiếp từ SQLite, trả `WeeklyProgressReport` với `publication_status = "preview"` (không lưu vào `weekly_reports`, không tạo checkpoint, vẫn liệt kê `pending_attempt_ids` và ẩn điểm các bài `pending_review`).
* **Tuần đã đóng (`period_end < today_vn`) — `LangGraph` `StateGraph` + `SqliteSaver` (`thread_id = f"uc10:{learner_id}:{period_start}"`):**
  1. **Node 1 `aggregate_initial_stats`:** Tính tất định `total_attempts`, `plan_completion_rate` (tính trên các tuần kế hoạch `approved` giao `[period_start, period_end]`), `recorded_scores`, `pending_attempt_ids`, `top_weaknesses` (Top-3 `active`) và thực hiện **idempotent `UPSERT`** vào `weekly_reports` (đặt `awaiting_teacher_review` nếu còn bài chờ duyệt). *(Tách ghi DB lên Node 1 trước `interrupt()` để khi resume không bao giờ ghi trùng).*
  2. **Conditional Edge:** Nếu `pending_attempt_ids` rỗng → đi thẳng Node 3; nếu khác rỗng → **Node 2 `await_teacher_reviews`** gọi `interrupt({"pending_attempt_ids": ...})` tạm dừng đồ thị khóa cứng phát hành cho người học (khi `learner` truy vấn kỳ tuần này trong lúc `awaiting_teacher_review`, trả trạng thái chờ cùng `pending_attempt_ids` và ẩn rỗng `recorded_scores = []`, `next_week_recommendations = []`; giáo viên phụ trách lớp vẫn xem được đủ số liệu hiện có).
  3. **Khi Giáo viên xử lý hàng đợi (`POST /api/teacher/reviews/{attempt_id}`):**
     * Kiểm tra RBAC (`attempt.class_id in actor.allowed_class_ids`), kiểm tra `status == "pending_review"`, khóa cứng `Approve` khi `overall_band is None`, bắt buộc `reason` khác rỗng cho `Override` và `Reject`.
     * *`Approve`:* giữ nguyên điểm AI, `status = "scored"`, `score_source = "teacher_verified"`, cập nhật `assessment_json.disclaimer = DISCLAIMER_TEACHER`.
     * *`Override`:* cập nhật điểm từng tiêu chí (3 tiêu chí với Speaking văn bản, 4 tiêu chí với Writing), tính lại tất định `overall_band = compute_band(...)`, `status = "scored"`, `score_source = "teacher_verified"`, cập nhật `assessment_json.disclaimer = DISCLAIMER_TEACHER`.
     * *`Reject`:* `status = "rejected"` (trigger SQLite khóa bất biến), loại khỏi mọi thống kê & không chạy `UC-05`.
     * Commit thay đổi `attempts` → ghi độc lập `record_audit_log` → nếu `Approve`/`Override` chạy `UC-05` trích điểm yếu → chỉ gọi `graph.invoke(Command(resume={"resolutions": ...}), config={"configurable": {"thread_id": thread_id}})` tiếp tục thẳng vào Node 3 khi bản ghi `weekly_reports` của kỳ tuần đã đóng tương ứng **đã tồn tại ở trạng thái `awaiting_teacher_review`** và đã hết bài `pending_review` (nếu báo cáo tuần đó chưa từng được mở/tạo thì bỏ qua; khi mở sau đó sẽ đi thẳng sang `published`).
  4. **Node 3 `finalize_and_publish`:** Áp biến thiên quyết định duyệt lên state checkpoint → chạy `verify_report_numbers` đối chiếu `100%` với SQLite → nếu tuần rỗng (`total_attempts == 0`) không gọi LLM mà gán lời nhắc lịch học cố định; ngược lại gọi `TIER_1` (`uc10_recommendations`) và kiểm chứng mọi con số trong khuyến nghị khớp snapshot → gọi `publish_report` cập nhật `publication_status = "published"`.
* **Báo cáo cấp lớp (`ClassWeeklyReport`):** Truy vấn trực tiếp cho `class_id ∈ actor.allowed_class_ids` (không bị khóa bởi `pending_review`); gom cụm `common_weaknesses` tất định trong từng `skill` bằng cosine `≥ 0.82`, xếp hạng giảm dần theo số học viên mắc phải (Top `5`).

---

## PHẦN 5: HỢP ĐỒNG API REST VÀ GIAO DIỆN NGƯỜI DÙNG

### 5.1. Chuẩn giao tiếp & Nhóm Endpoint REST (`backend/app.py`)
* **Quy tắc đồng bộ FastAPI:** Toàn bộ route gọi LLM hoặc SQLite đồng bộ **bắt buộc khai báo bằng `def`** (chạy trên threadpool của FastAPI, cấm `async def`) để không bao giờ block event loop khi frontend poll `GET /api/runs/{run_id}`.
* **Headers:** `X-Demo-User` (mọi API trừ `/api/health`, `/api/demo/accounts`, `/api/media/*`) và `X-Run-Id` (tùy chọn do frontend sinh để poll `GET /api/runs/{run_id}` hiển thị `AgentProgressStepper`).
* **Chuẩn lỗi thống nhất:** `{error_code, message_vi, details}` — riêng `422 SCORING_FAILED` bắt buộc trả `details.attempt_id` để UI hiển thị nút *"Thử chấm lại"*; `400 TOPIC_REJECTED` trả `details.suggested_topics` (`3` chủ đề).

| Nhóm | Endpoints chính | Ràng buộc DTO / Bảo mật trọng yếu |
| :--- | :--- | :--- |
| **Hệ thống & Auth** | `GET /api/health`, `GET /api/demo/accounts`, `POST /api/demo/select-account`, `GET /api/media/{kind}/{rel_path:path}`, `GET /api/runs/{run_id}`, `GET /api/system/metrics` | `select-account` cập nhật `last_login_at`; `/api/runs/{id}` chỉ chủ sở hữu hoặc giáo viên lớp; `/api/system/metrics` chỉ `teacher` |
| **Kho đề & Mục tiêu** | `GET /api/bank/items`, `GET /api/bank/items/{item_id}`, `GET /api/profile/goals`, `PUT /api/profile/goals` | Hỗ trợ lọc `skill`, `question_type`, `topic`, `difficulty`, `target_band`; mở script Listening qua `?attempt_id=...` sau khi nộp; `PUT goals` kiểm tra `exam_date ≥ today + 2` |
| **`UC-01` Placement** | `POST /api/placement/sessions`, `GET /api/placement/sessions/active`, `GET /api/placement/sessions/{id}`, `POST .../submit-step`, `POST .../skip-skill`, `POST .../cancel` | `active` trả phiên `in_progress` hiện tại hoặc `null` (khôi phục sau F5); `PlacementSessionDTO` trả kèm `current_item` (đã ẩn key/script) và `speaking_state`; thao tác chốt/bỏ/hủy yêu cầu `confirmed=True` |
| **`UC-02`/`04`/`07` Attempts** | `POST /api/uc04/generate`, `PUT /api/attempts/draft`, `POST /api/attempts/submit`, `POST /api/attempts/{id}/retry-scoring`, `GET /api/attempts`, `GET /api/attempts/{id}` | `submit` nhận `{item_id, confirmed, elapsed_seconds, activity_id?}` kèm `answers` (cho R/L) hoặc `essay_text` + `grading_mode` (`"standard"\|"council"`, cho Writing); `GET /api/attempts` hỗ trợ lọc `?item_id=&status=` (vd `status=draft` để khôi phục nháp) và trả **`AttemptSummary`** (không lộ bài làm); `GET /api/attempts/{id}` trả **`AttemptDetail`** (đủ `submission`, `assessment: dict\|None`, `flags`, `pending_reasons`, `review_reason`, `elapsed_seconds`, `scored_at`, ẩn điểm Band với learner khi `pending_review`, ghi `audit_logs(view_submission)` khi `teacher` mở); `retry-scoring` hỗ trợ `uc02`, `uc03`, `uc07` (`failed` hoặc kẹt `submitted`) |
| **`UC-03` Speaking** | `POST /api/speaking/sessions`, `GET /api/speaking/sessions/active`, `GET /api/speaking/sessions/{id}`, `POST .../turn`, `POST .../abandon` | `active` trả phiên đang mở hoặc `null` (khôi phục sau F5); `POST /api/speaking/sessions` nhận thêm `activity_id?` (tùy chọn từ `StudyPlan`); `SpeakingSessionDTO` trả kèm `prep_seconds_remaining` cho đồng hồ `60s` Part 2; `abandon` yêu cầu `confirmed=True` |
| **`UC-05` Memory & Plan** | `GET /api/weaknesses`, `PATCH /api/weaknesses/{id}`, `DELETE /api/weaknesses/{id}`, `GET /api/study-plans`, `POST /api/study-plans/generate`, `POST /api/study-plans/{id}/decision`, `PATCH /api/study-plans/{id}/activities/{act_id}` | `DELETE` yêu cầu `confirmed=True` và tự gỡ tham chiếu + đề xuất plan mới; `decision` nhận `approve \| reject` (+ `rejection_reason`) |
| **`UC-10` Reports & Chat** | `GET /api/reports/weekly`, `GET /api/teacher/review-queue`, `POST /api/teacher/reviews/{attempt_id}`, `GET /api/teacher/class-report`, `POST /api/assistant/chat` | Hợp nhất 1 route `GET /api/reports/weekly?learner_id=&period_start=` (trả `preview` cho tuần hiện tại, tự kích hoạt/trả checkpoint cho tuần đã đóng); `review-queue` trả kèm `pending_count` badge |

### 5.2. Thiết kế Giao diện Web (`frontend/src/` — `11` file nguồn phẳng)
* **Ngôn ngữ mặc định tiếng Việt**, giữ nguyên tiếng Anh cho thuật ngữ IELTS, đề bài, trích dẫn.
* **Các Shared Components trong `components.tsx`:**
  * `TopBar`: Demo Account Switcher (`Learner` / `Teacher`), điều hướng tab, huy hiệu đếm bài chờ duyệt (`badge`) cho Giáo viên.
  * `ScoreBadge`: Bắt buộc hiển thị ở mọi vùng có Band — gắn đúng chuỗi tiếng Việt `DISCLAIMER_AI` / `DISCLAIMER_TEACHER`; khi `status === "pending_review"` hiển thị trạng thái *"Đang chờ giáo viên thẩm định điểm"* và ẩn `100%` điểm số (kể cả `arbitration_metrics` ở `UC-07`).
  * `EssaySpanHighlighter`: Dùng `textParity.ts` (`Array.from(canonicalText)`) tô sáng chính xác `[start_char, end_char]` cho `UC-02` và `UC-07`.
  * `TimerBar`: Đồng hồ đếm ngược tham khảo theo `recommended_minutes` (cảnh báo quá giờ không tự thu bài cưỡng bức; nút `Tạm dừng` dừng giờ + lưu nháp `elapsed_seconds`); riêng `UC-01` đếm tiến không khóa giờ.
  * `ConfirmModal`: Bắt buộc xác nhận tường minh trước mọi thao tác không hoàn tác (`submit_section`, `cancel`/`abandon`, `memory_delete`, `Approve`/`Reject` kế hoạch, `Approve`/`Override`/`Reject` điểm).
  * `AudioPlayer` (Listening ẩn script trước nộp, mở sau nộp), `DataTableViewer` (bảng CSV + ảnh `chart.png` Task 1), `AgentProgressStepper` (poll `GET /api/runs/{run_id}` mỗi `800ms` khi đang chạy tác vụ LLM), `AssistantPanel` (khung chat nổi bên phải giữ nguyên ngữ cảnh RBAC của tài khoản hiện hành).
* **6 tệp màn hình chức năng:** `PlacementPage.tsx` (`UC-01`), `ReadingListeningPage.tsx` (`UC-04` sinh đề & làm bài R/L), `WritingPage.tsx` (`UC-02`/`UC-07` Writing chọn chế độ Chuẩn vs Hội đồng kèm bảng so sánh A/B/Moderator), `SpeakingPage.tsx` (`UC-03` Speaking 3 phần + đếm ngược `60s` Part 2), `PlanProgressPage.tsx` (`UC-05` mục tiêu, CRUD bộ nhớ điểm yếu, duyệt kế hoạch kèm nút *"Làm ngay"* truyền `activity_id` sang trang luyện tập + `UC-10` báo cáo tuần & lịch sử bài làm), `TeacherPage.tsx` (`UC-10` hàng đợi thẩm định tự khóa nút `Approve` khi `band === null`, form `Override` từng tiêu chí, báo cáo tổng hợp lớp & chỉ số quan sát hệ thống).

---

## PHẦN 6: KIỂM THỬ, ĐÁNH GIÁ TỰ ĐỘNG VÀ LỘ TRÌNH THỰC THI

### 6.1. Chiến lược Kiểm thử (`tests/` & `frontend/src/*.test.ts`)
* **Backend offline (`pytest -m "not live_api"` — `0` API quota):** Dùng `FakeLLMClient` + SQLite `tmp_path` + `BANK_DIR` tạm:
  * *Unit tests:* Toàn bộ hàm trong `deterministic.py`, `security.py` (path traversal, Nonce-XML, trace sanitizer giữ `error_detail`, triggers bất biến), `knowledge.py` (Startup Gate, chuẩn hóa đa định dạng bank, `check_plagiarism`, `vn_error_notes`).
  * *Contract tests:* Kiểm chứng `100%` 13 JSON Schemas `spec.md`, phong bì `ToolResult` của 15 công cụ, và tách DTO summary/detail.
  * *Integration tests:* Phủ trọn bộ **`EC-01.1..01.5`**, **`EC-02.1..02.6`**, **`EC-03.1..03.5`**, **`EC-04.1..04.5`**, **`EC-05.1..05.5`**, **`EC-07.1..07.5`**, **`EC-10.1..10.5`** và **`SEC-01..SEC-07`** (kịch bản test tách theo từng UC, không phụ thuộc ngược vào `evals/run_all.py`).
* **3 mốc kiểm chứng sớm API/PDF thật (`pytest -m live_api` — không dồn tới `T21`):**
  1. *Ngay sau `T06`:* Chạy `tests/integration/test_live_smoke.py` gọi thật `TIER_1`, `TIER_2` (với schema `WritingLLMOutput`), `embed_texts(768)` và `synthesize_speech` (1/2/3 giọng + 1 part dài `L001`) để bắt sớm lệch SDK/schema/TTS.
  2. *Ngay trong `T08`:* Chạy thật `scripts/prepare_assets.py --descriptors` tải & tách đủ `120` đoạn từ 2 PDF trong `band_descriptors.txt` (đổi sang `pdfplumber` ngay nếu `pypdf` dính 4 cột).
  3. *Ngay sau `T12` (`UC-02`):* Chạy spot-check nhanh `5–6` bài trong `writing_benchmark.jsonl` (khi có `GEMINI_API_KEY`) để kiểm hiệu chỉnh prompt và độ lệch `±0.5`/`±1.0` trước khi nhân bản sang `UC-07` và chạy đầy đủ ở `T21`.
* **Frontend (`cd frontend; npx vitest run`):** Kiểm tra parity `100%` `textParity.ts` với bộ fixture JSON của Python (`countWords` + Unicode code-point slicing), xác minh `ScoreBadge` ẩn hoàn toàn Band & `arbitration_metrics` khi `pending_review`, và khóa cứng `Approve` khi `band === null`.

### 6.2. Hệ thống Đánh giá Tự động & Hồi quy (`evals/`)
* **Chạy bằng 1 lệnh duy nhất:**
  `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports [--mock|--live]`
* **Cơ chế vận hành:**
  * Dùng bản sao `BANK_DIR` tạm và DB `tmp_path` để không làm bẩn kho đề thực tế.
  * Cache kết quả gọi LLM `--live` bằng 1 tệp JSONL gọn nhẹ (`data/runtime/eval_cache.jsonl`, khóa `(model_id, prompt_version, sha256(input))`) ngay trong `evals/run_all.py` (~15 dòng, không tạo thêm module/DB SQLite thứ hai).
  * Tính toàn bộ chỉ số bắt buộc `spec.md` §5.2 (`evals/metrics.py`): độ chính xác `±1.0` của `UC-01` trên `placement_profiles.jsonl`; **MAE**, `±0.5`/`±1.0`, **QWK**, `100%` quote & `descriptor_refs` cho `UC-02`, `UC-03`, `UC-07`; Precision/Recall đạo văn & lạc đề trên `plagiarism_and_offtopic.jsonl`; tỉ lệ đào sâu & `0%` lặp `UC-03`; tỉ lệ bắt câu sai (`≥ 85%`) & loại nhầm (`≤ 15%`) trên `rl_validator_trap/`; tỉ lệ `≥ 70%` giờ học & `0%` trùng bộ nhớ `UC-05`; `100%` gọi Moderator đúng ngưỡng & `MAE_council ≤ MAE_single`; `100%` chặn RBAC/injection `SEC-01..07`; tổng token, chi phí USD, độ trễ theo UC.
  * **So sánh hồi quy `02` phiên bản** (ghi rõ `model_id`, `prompt_version`, `dataset_version`):
    * `v1_baseline`: Nạp đủ `10` mức Band `0..9`, **không** `<sentence_index>`, **không** nạp bảng CSV Task 1, **không** nạp `vn_error_notes`, `max_retries = 0` (lỗi trích dẫn/schema ghi nhận trực tiếp vào tỉ lệ `quote_valid_rate` giảm để đối sánh với `v2`, không làm dừng tiến trình `run_all.py`).
    * `v2_harness_enhanced`: Tiền tố tĩnh Prompt Caching + `<sentence_index>` + bảng CSV Task 1 + `vn_error_notes` + tự định vị Unicode quote + `BoundedSelfCorrection (<= 2)` + so sánh đối chứng `UC-02` vs `UC-07`.
  * Xuất báo cáo JSON + Markdown vào `evals/reports/` và tự xuất tối thiểu `01` bản ghi trace đã ẩn danh hóa cho mỗi UC vào `traces/`.

### 6.3. Lộ trình chia Giai đoạn Triển khai (đầu vào cho `tasks.md`)
1. **Giai đoạn 1 — Nền tảng & Ranh giới tất định:** `pyproject.toml`, `config.py`, `schemas.py`, `deterministic.py`, `db.py` (11 bảng + 3 triggers + seed + retention), `security.py`.
2. **Giai đoạn 2 — Tri thức, LLM & Harness lõi:** `llm.py` (`GeminiClient` + `FakeLLMClient`), `knowledge.py` (`BankService` + `KnowledgeIndex`), `scripts/prepare_assets.py` (trích PDF descriptors, tạo `.npz`, tạo `.wav` tĩnh, tạo `placement_profiles.jsonl`), `skills/` (4 kỹ năng tiếng Anh), `harness.py` (`ToolGateway`, `LoopDetector`, `RunTracer`, `AttemptService`, `AssistantAgent`).
3. **Giai đoạn 3 — 07 Use Cases & REST API:** `uc05` → `uc02` → `uc07` → `uc01`, `uc03`, `uc04` → `uc10` → `app.py` (kèm trọn bộ integration test `EC-*` & `SEC-01..07` theo từng UC).
4. **Giai đoạn 4 — Giao diện Web & Parity:** Khởi tạo `frontend/`, `textParity.ts` + `vitest`, `api.ts`, `components.tsx`, 6 trang chức năng & `App.tsx`.
5. **Giai đoạn 5 — Đánh giá Hồi quy & Bàn giao:** `evals/{metrics,run_all}.py`, chạy đánh giá hồi quy `v1` vs `v2` & `UC-02` vs `UC-07`, xuất `traces/`, viết lại `AGENTS.md`, `README.md` và đồng bộ tài liệu `docs/`.
