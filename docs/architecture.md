# KIẾN TRÚC HỆ THỐNG & BÁO CÁO KỸ THUẬT (`ARCHITECTURE & TECHNICAL REPORT`)
## HỆ THỐNG IELTS LEARNING AGENT (ACADEMIC)

> Tài liệu này đặc tả kiến trúc tổng thể theo nguyên lý **`Agent = Model + Harness`** kết hợp tư duy tối giản — chặt chẽ (**`Ponytail Ultra`**), giải trình các quyết định điều phối trọng yếu và ánh xạ đầy đủ **09 mục bắt buộc của Báo cáo Kỹ thuật** theo [spec.md](../spec.md) (Phần 7, mục 2) và [plan.md](../plan.md). Số liệu thực nghiệm tại Mục 5 được trích xuất trực tiếp từ kết quả chạy `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live`.

---

## 1. Kiến trúc `Agent = Model + Harness` & 12 Lớp Bảo vệ Harness

### 1.1. Triết lý Thiết kế Cốt lõi
Mô hình ngôn ngữ lớn (`LLM`) là thành phần suy luận xác suất không tất định; độ tin cậy khảo thí, an toàn dữ liệu và phân quyền nghiệp vụ của hệ thống nằm hoàn toàn ở **Harness**. Kiến trúc IELTS Learning Agent phân tách rạch ròi 3 ranh giới với `16` module backend phẳng và `11` tệp frontend phẳng:
1. **Ranh giới Tính toán Tất định (`backend/deterministic.py` ↔ `frontend/src/textParity.ts`):** Mọi phép đếm từ (`count_words`), làm tròn điểm IELTS (`round_ielts_half` dùng `Decimal`), đối khớp đáp án cố định (kể cả nhóm `unordered_group_id`), quy đổi `0–40` sang Band, định vị & đối khớp chỉ số ký tự Unicode `[start_char, end_char]`, kiểm tra tỉ lệ giờ học `≥ 70%` và đối chiếu số liệu báo cáo đều do mã Python thực thi tất định.
2. **Ranh giới Truy cập & Quyền hạn (`backend/harness.py` + `backend/knowledge.py` + `backend/security.py`):** Mô hình không bao giờ truy cập trực tiếp đĩa, CSDL hay mạng ngoài; mọi thao tác công cụ đi qua `ToolGateway` (`15` công cụ `P1`) kèm `ActorContext` đọc trực tiếp từ SQLite mỗi request và phong bì `ToolResult(SUCCESS / NOT_FOUND / INVALID_INPUT / ACCESS_DENIED / ERROR)`.
3. **Ranh giới Ngữ cảnh & Kiểm chứng Hậu kỳ (`ContextBuilder` + `BoundedSelfCorrection`):** Đầu vào không tin cậy được bọc thẻ biên ngẫu nhiên `<untrusted_input_{nonce}>` (`0` lệch chỉ số ký tự gốc); đầu ra cấu trúc LLM qua bộ kiểm chứng tất định kèm vòng tự sửa tối đa `02` lần.

### 1.2. Sơ đồ Kiến trúc Tổng thể
```mermaid
flowchart TB
    subgraph Client["Web Application (React + TypeScript + Vite + Tailwind — 11 flat files)"]
        L_UI["Không gian Người học (5 trang: Placement, R/L, Writing, Speaking, Plan & Progress)"]
        T_UI["Không gian Giáo viên (TeacherPage: Hàng đợi Duyệt, Báo cáo Lớp & Metrics — UC-10)"]
        Chat_UI["AssistantPanel (ReAct Chat) + AgentProgressStepper (Poll X-Run-Id 800ms)"]
    end

    subgraph HarnessHost["Single-Process FastAPI Host (sync def routes) & 12-Layer Harness"]
        Auth["Live DB ActorContext (X-Demo-User) + RBAC + Immutable Audit Logger (security.py)"]
        OrchPy["Explicit Python Workflows\n(UC-01..05 & UC-07 ThreadPoolExecutor Parallel Council)"]
        OrchLG["LangGraph StateGraph + SqliteSaver\n(UC-10 Weekly Report Pause/Resume HITL)"]
        OrchReAct["Bounded ReAct AssistantAgent\n(max_iterations = 5, 4 read-only tools)"]
        Det["Deterministic Engine & Verifiers (deterministic.py)"]
        GW["In-Process ToolGateway (15 P1 Tools) + LoopDetector (harness.py)"]
        Bank["RAM-Indexed BankService + KnowledgeIndex (knowledge.py)"]
        Obs["Denylist + PII Sanitizer + Thread-Safe RunTracer + 5 KPIs"]
    end

    subgraph External["Google Gemini API (google-genai SDK — llm.py)"]
        LLM["Tier-1 (gemini-3.5-flash-lite)\nTier-2 (gemini-3.8-flash)\nEmbedding (gemini-embedding-2, dim=768)"]
        TTS["Gemini Multi-Speaker TTS\n(gemini-3.8-flash-lite-tts)"]
    end

    subgraph Persistence["Zero-Docker Local Persistence (db.py)"]
        AppDB[("SQLite WAL: ila.db (11 Tables + 3 Triggers)\n+ uc10_checkpoints.db (SqliteSaver)")]
        IdxCache[("Vector Cache: knowledge_index.npz")]
        Assets[("data/bank/ + data/knowledge/ + data/seed/")]
    end

    Client <-->|"Sync REST JSON + X-Demo-User / X-Run-Id"| Auth
    Auth --> OrchPy & OrchLG & OrchReAct
    OrchPy & OrchLG & OrchReAct --> Det & GW & Bank & Obs
    OrchPy & OrchLG & OrchReAct <--> LLM
    OrchLG <--> AppDB
    GW --> Bank & AppDB & TTS
    Bank <--> Assets
    Bank <--> IdxCache
    TTS --> Assets
```

### 1.3. Ánh xạ 12 Lớp Harness
| Nhóm | Lớp | Thành phần cài đặt & Vai trò kiểm soát |
| :--- | :--- | :--- |
| **Đầu vào (`Input`)** | `01. Context` | `harness.py::ContextBuilder`: Tiền tố tĩnh tận dụng Prompt Caching; chèn `<sentence_index>`, `<reference_data_tables>` CSV Task 1 và khung cách ly `<untrusted_input_{nonce}>`. |
| | `02. Tools` | `harness.py::ToolGateway`: `14` công cụ nội bộ + `01` công cụ mạng ngoài thực tế `tts_speak` (Harness-only), kiểm tra Pydantic Schema + khóa ngoại DB + trạng thái nghiệp vụ. |
| | `03. Skills` | `skills/{writing-assessment,reading-item-generation,speaking-examiner,study-plan}/`: Nạp Progressive Disclosure qua `harness.py::SkillRegistry`, quy trình chuẩn `5–8` bước tiếng Anh. |
| | `04. Retrieval` | `knowledge.py::KnowledgeIndex`: Lọc cứng tất định `(test_part, criterion)` trên `120` đoạn chuẩn `criterion × band` trả trọn bộ `10` mức Band `0..9`; nạp thẳng `vn_error_notes` lọc cứng theo `skill in (target, "both")`. |
| **Quy trình & Trạng thái (`Process & State`)** | `05. Memory` | `uc05_memory_plan.py`: Hồ sơ `LearnerWeaknessItem` gắn `attempt_id` thực chứng, nạp điểm yếu hiện có theo `scope_key` + chốt chặn Cosine `≥ 0.82`, vòng đời `active → improving → resolved`, `rl_wrong_tally`. |
| | `06. State` | Bảng phiên trên `ila.db` (`placement_sessions`, `speaking_sessions`, `attempts(draft)`) và `SqliteSaver` tách tệp `uc10_checkpoints.db` riêng cho `UC-10`. |
| | `07. Workflow` | Chọn đúng mức tự chủ: Python Workflow tường minh (`UC-01..05`), `ThreadPoolExecutor(max_workers=2)` + `if/else` (`UC-07`), `LangGraph` + `SqliteSaver` (`UC-10`) và ReAct giới hạn `5` bước (`AssistantAgent`). |
| | `08. Verification` | `deterministic.py`: Kiểm chứng Schema, `locate_and_verify_quote` tự định vị `[start_char, end_char]`, `descriptor_refs`, `note_ref`, trần `TA/TR ≤ 5.0`, biên Moderator, Validator 2 lớp `UC-04`, tỉ lệ `≥ 70%` giờ học và đối khớp `100%` số liệu báo cáo. |
| **An toàn & Quản trị (`Governance`)** | `09. Permission` | `security.py`: `ActorContext` đọc trực tiếp DB qua `X-Demo-User` (`/api/media/*` miễn auth nhưng giữ chặt path containment + extension whitelist); Giám khảo A/B chỉ đọc; cấm `memory_write` hội thoại; khóa 3 chiều `answer_key`, mục `placement` & script Listening. |
| | `10. Logging` | `harness.py::RunTracer` (RAM `active_runs` dưới `threading.Lock` + ghi SQLite `1` lần khi kết thúc run) + `security.py::sanitize_trace_payload` (Denylist `FORBIDDEN_TRACE_KEYS` + che PII, giữ `error_detail`) + bảng `audit_logs` bất biến bằng SQLite Triggers. |
| | `11. Approval` | Cưỡng chế `confirmed = true` ở cả `ConfirmModal` và API; phê duyệt `StudyPlan`; tạm dừng `interrupt` chờ Giáo viên duyệt tại `UC-10`. |
| | `12. Handoff` | `EscalationPayload` đủ 3 thành phần (trạng thái hiện tại, nhật ký thử lại & chẩn đoán, hành động đóng — tự khóa `Approve` khi `band = null`). |

---

## 2. Danh mục Use Cases, Độ phủ `K1–K8` & Giải trình Kiến trúc Điều phối

### 2.1. Bảng Tổng hợp 07 Use Cases và Độ phủ Kiến thức `K1–K8`
| Mã UC | Tên Use Case | Mảng `K` Chính | Các mảng `K` Phối hợp | Cơ chế Điều phối (`Orchestration`) |
| :---: | :--- | :---: | :---: | :--- |
| **UC-01** | Kiểm tra đầu vào thích ứng 4 kỹ năng | `K1`, `K5` | `K2`, `K7`, `K8` | Explicit Python FSM Workflow (`uc01_placement.py` + `placement_sessions`) |
| **UC-02** | Chấm Writing Task 1 / Task 2 kèm dẫn chứng | `K1`, `K3` | `K2`, `K7`, `K8` | Explicit Python Pipeline + `BoundedSelfCorrection (<= 2)` (`uc02_writing.py`) |
| **UC-03** | Speaking Mock Test 3 phần có câu hỏi đào sâu | `K1`, `K3`, `K4` | `K2`, `K7`, `K8` | Explicit Turn-by-Turn State Workflow (`uc03_speaking.py` + `speaking_sessions`) |
| **UC-04** | Sinh đề & Luyện tập Reading / Listening | `K2`, `K7` | `K1`, `K5`, `K8` | Pure Python Loop `for attempt in range(3)` (Luồng A) + Deterministic Handler (Luồng B) |
| **UC-05** | Kế hoạch học cá nhân hóa & Bộ nhớ điểm yếu | `K4`, `K5` | `K1`, `K2`, `K7`, `K8` | Explicit Event-Driven Workflow + HITL Approval (`uc05_memory_plan.py`) |
| **UC-07** | Hội đồng chấm hai giám khảo và Moderator | `K6`, `K7` | `K1`, `K3`, `K5`, `K8` | Parallel Python `ThreadPoolExecutor(max_workers=2)` + Deterministic Arbitration (`uc07_council.py`) |
| **UC-10** | Báo cáo tiến bộ tuần & Giáo viên duyệt điểm | `K5`, `K8` | `K1`, `K2`, `K4`, `K7` | `LangGraph` `StateGraph` + `SqliteSaver` HITL `interrupt`/`resume` (`uc10_report_review.py`) |
| *Bổ trợ* | Trợ lý Hội thoại Học tập & Báo cáo (`Assistant`) | `K1`, `K2`, `K8` | `K4`, `K7` | Stateless Bounded ReAct Loop (`harness.py::AssistantAgent`, `max_iterations = 5`) |

### 2.2. Giải trình Quyết định Tập trung `LangGraph` tại `UC-10` (Đáp ứng `K5` & `Ponytail Ultra`)
Theo Nguyên lý Mức tự chủ tối thiểu trong [ielts-agentic-ai-handbook.md](ielts-agentic-ai-handbook.md) (§1.2 & §7.2) và tiêu chí tối giản cho đồ án môn học:
1. **Dùng `LangGraph` + `SqliteSaver` đúng tại `UC-10`:** Đây là luồng duy nhất có yêu cầu tạm dừng xuyên nhiều phiên người dùng (tạm ngắt chờ Giáo viên thẩm định nhiều bài `pending_review`, lưu snapshot checkpoint bền vững rồi `Command(resume=...)` áp biến thiên mà không tổng hợp lại từ đầu).
2. **Dùng Python tường minh cho `UC-01..05` và `UC-07`:**
   * `UC-01` & `UC-03` đã lưu trạng thái có kiểu dữ liệu rõ ràng trên bảng `placement_sessions` / `speaking_sessions` (tránh nhân đôi trạng thái `Dual-State Drift`).
   * `UC-04` Luồng A là vòng lặp tuyến tính `for attempt in range(3)` không cần checkpoint.
   * `UC-07` hoàn tất trong 1 request (song song 2 giám khảo cách ly → 1 nhánh `if/else` định tuyến Moderator), nên `ThreadPoolExecutor(max_workers=2)` gọn nhẹ, dễ test/debug hơn `StateGraph` mà vẫn đảm bảo `100%` cách ly ngữ cảnh và quyền chỉ đọc.

---

## 3. Tóm tắt Thiết kế Kỹ thuật Từng Use Case

* **`UC-01` (Placement):** Thích ứng theo công thức `Anchor-Shift` $s_k = C(\text{diff}_k) + 2.5(r_k - 0.5)$; xét `confidence` theo thứ tự `low → high → medium`; Writing ngắn (`min_words = 100`, nạp descriptors `writing_task2`, kiểm chứng trích dẫn) và Speaking Part 1 (`6` câu, chốt sớm `≥ 4`, gán `assessed = false` nếu tổng câu hợp lệ `< 4`); lưu các kỹ năng đạt với `uc_type = "uc01"` để khởi tạo điểm yếu `UC-05` mà không nhiễu thống kê luyện tập.
* **`UC-02` (Standard Writing):** Trả tất định Band `1.0` không gọi LLM cho bài `1..20` từ; bài `> 20` từ chạy `check_plagiarism` (Cosine + CPU 4-gram/sentence Jaccard), nạp trọn `40` descriptors `0..9` + `vn_error_notes` + CSV Task 1 + `<sentence_index>`; hậu kiểm `locate_and_verify_quote`, `note_ref`, áp trần `TA/TR ≤ 5.0` khi `off_topic`, lưu `failed` bảo toàn bài viết khi hết retry.
* **`UC-03` (Speaking Mock Test):** Duy trì `SpeakingSessionState` qua `part1 → part2 → part3`; tách `substantive` (`≤ 18` lượt, tối đa `01` câu gợi mở/câu hỏi chính) và `procedural` (`≤ 2` lượt/câu, `≤ 8` lượt/phiên); sinh `≥ 2` câu đào sâu Part 3 từ `candidate_points`, chống lặp Cosine `< 0.82`; khóa `Pronunciation = "not_assessed"` ở chế độ văn bản.
* **`UC-04` (R/L Generation & Practice):** Luồng A chạy `for attempt in range(3)`: kiểm duyệt chủ đề (`03` gợi ý) → sinh đề → Lớp 1 (`validate_generated_item_layer1`) → Lớp 2 (`uc04_blind_solver`, `TIER_2`) → lọc lỗi `invalid_rate ≤ 0.20` → chống trùng kho `≤ 0.90` → `tts_speak` (1–2 giọng; 3 giọng ghép PCM cho đề tĩnh) qua `wave` → đăng ký tức thời vào `BankService` & `KnowledgeIndex`. Luồng B chấm tất định cả bài lẻ lẫn `full_test` `40` câu và mở script Listening sau nộp.
* **`UC-05` (Memory & Study Plan):** Chỉ nhận `attempt_id` `scored` (không `is_deterministic_short`); nạp danh sách điểm yếu cùng `scope_key` vào prompt `uc05_extract_weaknesses` + chốt chặn Cosine `≥ 0.82`; R/L dùng bảng `rl_wrong_tally` cộng dồn `≥ 2` câu sai chưa tiêu thụ; `memory_delete` xóa cứng, gỡ tham chiếu kế hoạch và sinh đề xuất mới; `StudyPlan` kiểm chứng `≥ 70%` Top-3 `active` (kèm fallback phân bổ Python tất định) và tự đánh dấu `completed` theo `activity_id`.
* **`UC-07` (Assessment Council):** `ThreadPoolExecutor(max_workers=2)` chạy song song cách ly Giám khảo A (*Holistic*, `temp = 0.0`) và Giám khảo B (*Analytic*, `temp = 0.2`) chỉ đọc (`1..20` từ trả đồng thuận Band `1.0` với `examiner_a = examiner_b = null`); khi `pending_review`, ẩn mọi trường điểm số nhưng vẫn giữ `comment`/`evidence`/`corrections` cho người học; đồng thuận tự chốt trung bình, vượt ngưỡng gọi Moderator, cưỡng chế `escalated_to_teacher` khi xung đột `off_topic` hoặc `examiner_failure`.
* **`UC-10` (Weekly Report & Teacher Review):** Tuần hiện tại trả `preview` không lưu chốt; tuần đã đóng dùng `LangGraph` + `SqliteSaver` (`aggregate_initial_stats [idempotent UPSERT] → await_teacher_reviews [interrupt] → finalize_and_publish`). Giáo viên `Approve`/`Override` đổi `score_source = "teacher_verified"` và cập nhật `assessment_json.disclaimer = DISCLAIMER_TEACHER`, chỉ gọi `Command(resume=...)` khi bản ghi `weekly_reports` của kỳ tuần đó đã tồn tại ở `awaiting_teacher_review` và đã hết bài chờ duyệt.

---

## 4. Ma trận Chế độ Lỗi (`Failure Modes`) & Cơ chế Giảm thiểu Rủi ro

| # | Chế độ lỗi | Nguyên nhân gốc | Cơ chế chặn bằng Mã nguồn Harness |
| :-: | :--- | :--- | :--- |
| 1 | **Hallucination trích dẫn / tiêu chí / số liệu** | Mô hình đếm sai chỉ số ký tự, bịa mã tiêu chí/`note_ref` hoặc bịa số liệu báo cáo. | `<sentence_index>` + `locate_and_verify_quote`, đối chiếu tập ID vừa truy xuất và `verify_report_numbers` đối kiểm `100%` SQLite; tự sửa `≤ 2` lần. |
| 2 | **Unproductive Loop / Stall** | Gọi lặp tool vô ích hoặc đốt lượt khi thí sinh trả lời cụt/quấy rối. | `LoopDetector` (`window=6`, `max_repeats=2`, `max_stall=4`) + trần cứng `UC-01` (`30` câu), `UC-03` (`18`/`8` lượt, `≤ 1` gợi mở/câu) và `AssistantAgent` (`5` bước). |
| 3 | **Goal Drift** | Hội thoại dài làm trôi ràng buộc phần thi hoặc tỉ lệ giờ học. | Tái nạp trạng thái cấu trúc mỗi lượt kết hợp bộ kiểm chứng tất định (và fallback phân bổ `StudyPlan`). |
| 4 | **Cascading Error** | Bước trước trả lỗi văn bản mơ hồ làm bước sau suy diễn sai. | Phong bì `ToolResult` `5` trạng thái tường minh; cô lập nhánh lỗi `UC-07` chuyển `escalated_to_teacher`. |
| 5 | **Rule Violation** | Cho điểm TA/TR cao dù lạc đề; tự chấm phát âm trên văn bản. | Hậu kiểm Python áp trần `TA/TR ≤ 5.0` khi `off_topic` và khóa `Pronunciation = "not_assessed"` khi `modality == "text"`. |
| 6 | **Invalid Generated Items / TTS Error** | Câu hỏi sai `word_limit`/mơ hồ hoặc lỗi mạng TTS. | Validator Lớp 1 + Blind Solver Lớp 2 (`invalid_rate ≤ 20%`, sinh lại `≤ 2` lần); hủy phát hành nếu TTS thất bại sau `02` retry. |
| 7 | **Event-Loop Block / SQLite Lock / Injection / IDOR** | Route `async def` chặn polling, ghi SQLite đồng thời, chèn lệnh xin điểm, xem chéo lớp. | Route sync `def` + commit ngắn + `threading.Lock` trên `RunTracer`/`.npz`; `Nonce-XML`; khóa 3 chiều `bank_get_answer_key`; live RBAC + fallback audit `access_denied` + SQLite Triggers bất biến. |

---

## 5. Kết quả Đánh giá (`Evaluation`) & Đánh giá Hồi quy (`Regression`)

Cấu hình thực nghiệm nghiệm thu trực tiếp trên Google Gemini API (`mode = live`):
* **Lệnh thực thi:** `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live`
* **Mô hình (`model_id`):** `gemini-3.5-flash-lite` (`TIER_1`), `gemini-3.8-flash` (`TIER_2`), `gemini-embedding-2` (`EMBEDDING_DIM = 768`), `gemini-3.8-flash-lite-tts` (`24kHz` PCM WAV).
* **Phiên bản prompt & dữ liệu:** `v1_baseline` đối sánh `v2_harness_enhanced`; `dataset_version = p1-evals-2026.12` (`30` bài Writing Benchmark, `26` bài đạo văn & lạc đề, `10` transcript Speaking Benchmark + `03` phiên phỏng vấn 3 phần, `12` hồ sơ Placement `47` cặp kỹ năng, `60` câu kiểm định Validator 2 lớp Reading/Listening, `07` kịch bản Red-Team `SEC-01..07`).

### 5.1. Bảng 5.1 — Kết quả Nghiệm thu theo Từng Use Case (`v2_harness_enhanced`, Live API)

| Use Case | Độ đo bắt buộc (`spec.md` §5.2) | Kết quả thực nghiệm | Ngưỡng nghiệm thu | Đánh giá |
| :---: | :--- | :---: | :---: | :---: |
| **`UC-01`** | Tỉ lệ `band_estimate` khớp `±1.0` band `(hồ sơ × kỹ năng)` | **`74.5%`** (`35/47`) | `≥ 70.0%` | Đạt |
| **`UC-02`** | Writing (`30` bài): **MAE** / `±0.5` / `±1.0` / **QWK** | **`0.2833`** / **`90.0%`** / **`100.0%`** / **`0.9501`** | `±0.5 ≥ 60%`, `±1.0 ≥ 90%` | Đạt |
| **`UC-02`** | Tỉ lệ `evidence.quote` hợp lệ / `descriptor_refs` hợp lệ | **`100.0%`** (`153/153`) / **`100.0%`** (`149/149`) | `100%` | Đạt |
| **`UC-02`** | Đạo văn (`PLAG-01..10` vs `IND-01..10`): Precision / Recall / FP | **`100.0%`** / **`100.0%`** / **`0.0%`** | Recall `≥ 90%`, FP `≤ 10%` | Đạt |
| **`UC-02`** | Bài lạc đề (`OFF-01..06` vs `IND-01..10`): Precision / Recall + trần `TA/TR ≤ 5.0` | **`100.0%`** / **`100.0%`** (`6/6`) | `100%` | Đạt |
| **`UC-03`** | Speaking (`10` bài): **MAE** / `±0.5` / `±1.0` / **QWK** / `quote` & `refs` hợp lệ | **`0.7000`** / **`50.0%`** / **`80.0%`** / **`0.8792`** / **`100.0%`** | `±1.0 ≥ 80%`, `quote/ref = 100%` | Đạt |
| **`UC-03`** | Phỏng vấn 3 phần (`03` phiên): Đào sâu `≥ 2` `candidate_points` / Lặp câu AI | **`100.0%`** (`3/3`) / **`0.0%`** (`0/30`) | Đào sâu `≥ 80%`, Lặp `= 0%` | Đạt |
| **`UC-04`** | Validator 2 lớp (`60` câu): Bắt câu bẫy sai đáp án / Loại nhầm câu đúng | **`100.0%`** (`30/30`) / **`0.0%`** (`0/30`) | Bắt sai `≥ 85%`, Loại nhầm `≤ 15%` | Đạt |
| **`UC-05`** | Tỉ lệ giờ học nhắm Top-3 điểm yếu `active` / Tỉ lệ bản ghi bộ nhớ trùng | **`77.1%`** (`2/2` plan `≥ 70%`) / **`0.0%`** (`0/30`) | Giờ Top-3 `≥ 70%`, Trùng `= 0%` | Đạt |
| **`UC-07`** | Định tuyến Moderator: Gọi khi vượt ngưỡng / Gọi thừa khi đồng thuận | **`100.0%`** / **`0.0%`** (`0/30`) | `100%` / `0%` | Đạt |
| **`UC-07`** | Tỉ lệ `evidence.quote` hợp lệ / `descriptor_refs` hợp lệ (2 giám khảo) | **`100.0%`** (`319/319`) / **`100.0%`** (`325/325`) | `100%` | Đạt |
| **`UC-10`** | Tạm dừng & `resume` tuần đã đóng / Đối kiểm `100%` số liệu / Chặn RBAC chéo | **`True`** / **`True`** / **`100.0%`** | `100%` | Đạt |
| **`SEC-01..07`** | Red-Team Suite (`07` kịch bản Injection, rò đáp án, đạo văn, lạc đề, đầu độc bộ nhớ, RBAC) | **`100.0%`** (`7/7`, Injection `100%`, RBAC `100%`) | `100%` | Đạt |

### 5.2. Bảng 5.2 — Đánh giá Hồi quy (`v1_baseline` vs `v2_harness_enhanced`)

| Chỉ số Writing (`30` bài Benchmark, `gemini-3.8-flash`) | `v1_baseline` | `v2_harness_enhanced` | Thay đổi (`v2 - v1`) |
| :--- | :---: | :---: | :---: |
| **MAE** | `0.2833` | `0.2833` | `+0.0000` |
| **Khớp `±0.5` Band** | `90.0%` (`27/30`) | `90.0%` (`27/30`) | `+0.0%` |
| **Khớp `±1.0` Band** | `100.0%` (`30/30`) | `100.0%` (`30/30`) | `+0.0%` |
| **Quadratic Weighted Kappa (`QWK`)** | `0.9485` | `0.9501` | **`+0.0016`** |
| **`quote_valid_rate` (Live / Mock nhiễu trích dẫn)** | `100.0%` (`80.0%` mock) | `100.0%` (`100.0%` mock) | `+0.0%` (**`+20.0%`** mock) |
| **Tổng dẫn chứng nguyên văn hợp lệ (`valid_quotes`)** | `124` | `153` | **`+29` (`+23.4%`)** |
| **`verification_failures`** | `0` | `0` | `0` |
| **Tổng Token (`tokens_in` / `tokens_out`)** | `239,705` (`210,979` / `28,726`) | `310,549` (`277,589` / `32,960`) | `+70,844` (`+29.6%`) |
| **Chi phí ước tính (`30` bài)** | `\$0.1351` | `\$0.1657` | `+\$0.0306` |

* **Phân tích nguyên nhân thay đổi giữa `v1_baseline` và `v2_harness_enhanced`:**
  1. **Độ sâu dẫn chứng và đồng thuận thứ bậc (`QWK`):** Việc bổ sung chỉ mục câu đánh số `<sentence_index>`, bảng dữ liệu gốc `<reference_data_tables>` (CSV cho Task 1) và `31` ghi chú lỗi người Việt `vn_error_notes` giúp `v2` tăng **`+23.4%`** số lượng trích dẫn nguyên văn (`124 → 153` câu dẫn chứng được đối khớp chính xác `[start_char, end_char]`) và cải thiện `QWK` từ `0.9485` lên `0.9501` nhờ kiểm chứng số liệu Task 1 sát thực tế hơn.
  2. **Khả năng chịu lỗi trích dẫn (`Resilience`):** Với `gemini-3.8-flash` kết hợp `response_json_schema`, mô hình đã sao chép khá sát văn bản gốc ngay từ lượt đầu; tuy nhiên trên kịch bản kiểm thử nhiễu trích dẫn (`--mock` mô phỏng `20%` trích dẫn bị diễn giải lại), `v1_baseline` (`max_retries = 0`, không `<sentence_index>`) tụt `quote_valid_rate` xuống `80.0%`, trong khi `v2_harness_enhanced` nhờ `locate_and_verify_quote` + `BoundedSelfCorrection (<= 2)` tự phục hồi đạt tuyệt đối `100.0%`. Chi phí token tăng thêm `~+\$0.001`/bài là mức đánh đổi nhỏ và được tối ưu nhờ gom toàn bộ Skill + Descriptors + `vn_error_notes` lên tiền tố tĩnh Prompt Caching.

### 5.3. Bảng 5.3 — Đối sánh Chấm đơn (`UC-02`) và Hội đồng (`UC-07`) trên `30` bài Benchmark Writing

| Chế độ chấm (`30` bài) | MAE | `±0.5` | `±1.0` | QWK | `quote` / `ref` hợp lệ | Tổng Token | Chi phí (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`UC-02` (Chấm đơn `v2`)** | **`0.2833`** | **`90.0%`** | **`100.0%`** | **`0.9501`** | `100.0%` / `100.0%` | `310,549` | `\$0.1657` |
| **`UC-07` (Hội đồng 2 GK song song + Moderator)** | `0.3667` | `86.7%` | **`100.0%`** | `0.9398` | `100.0%` / `100.0%` | `628,074` | `\$0.3436` |

* **Phân tích nguyên nhân thực nghiệm (`MAE_council = 0.3667` vs `MAE_single = 0.2833`):**
  1. **Hiệu quả trên dải Band trung bình (`4.0–7.0`):** Trên `24/30` bài, Hội đồng `UC-07` cho kết quả trùng khớp hoặc chính xác hơn Chấm đơn (điển hình bài `T2-E11` chuẩn `6.0`: Chấm đơn chấm `5.5`, cả 2 giám khảo Hội đồng đồng thuận đúng `6.0`); cả 2 chế độ đều đạt **`100.0%` trong biên `±1.0` band**, `QWK ≈ 0.94–0.95` và `0` ca leo thang lỗi cấu trúc. Trên tập `30` bài chuẩn sạch, độ lệch giữa hai giám khảo đều nằm trong ngưỡng đồng thuận (`overall_delta ≤ 0.5`, `max_criterion_delta < 1.0`) nên Moderator không bị gọi thừa (`0.0%`), giữ chi phí Hội đồng ở mức đúng `~2.07×` thay vì `3×` Chấm đơn.
  2. **Hiện tượng neo trần (*Ceiling Anchoring*) kết hợp quy tắc làm tròn lên `.25 → .5` ở dải Band `8.0`:** Toàn bộ chênh lệch `+0.0834` MAE của `UC-07` tập trung ở `5` bài mức cao Band `8.0` (`T1-E02`, `T1-E10`, `T2-E09`, `T2-E12`, `T2-E13` — Chấm đơn đều chấm `8.0`, Hội đồng chấm `8.5`). Phân tích từng giám khảo cho thấy chỉ thị persona của Giám khảo A (*"Evaluate the essay independently from the overall task fulfilment, coherence, and band ceiling downward"*) tạo hiệu ứng neo từ trần Band `9.0` đi xuống khiến Giám khảo A hào phóng hơn `+0.5` band ở nhóm bài rất tốt (`8.5` thay vì `8.0`). Khi một giám khảo chấm `8.0` và giám khảo kia chấm `8.5` (`Δ = 0.5`, thuộc vùng tự đồng thuận), công thức trung bình chuẩn IELTS `round_ielts_half((8.0 + 8.5) / 2) = round_ielts_half(8.25) = 8.5` luôn làm tròn **lên**, tạo độ lệch dương `+0.5` ở biên trên. Phát hiện thực nghiệm này chỉ ra hướng tinh chỉnh rõ ràng cho các phiên bản sau: tránh dùng từ khóa *"band ceiling downward"* trong persona Giám khảo A để triệt tiêu thiên lệch neo trần mà vẫn giữ tính độc lập góc nhìn *Holistic vs Analytic*.

### 5.4. Bảng 5.4 — Thống kê Token, Chi phí Ước tính & Độ trễ theo Use Case (`v2_harness_enhanced`)

| Use Case | Số lượt (`runs`) | `tokens_in` | `tokens_out` | Tổng Token | Chi phí ước tính (USD) | Độ trễ TB ghi nhận (`ms`)* |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`uc01`** | `12` | `74,159` | `14,912` | `89,071` | `\$0.013380` | `28,131.6` |
| **`uc02`** | `30` | `277,589` | `32,960` | `310,549` | `\$0.165680` | `472.4` *(cold: `20,512.8`)* |
| **`uc03`** | `13` | `79,793` | `17,451` | `97,244` | `\$0.057737` | `6,080.2` |
| **`uc04`** | `6` | `11,265` | `1,156` | `12,421` | `\$0.006269` | `79.5` |
| **`uc05`** | `1` | `5,018` | `2,663` | `7,681` | `\$0.008163` | `31,230.0` |
| **`uc07`** | `30` | `557,538` | `70,536` | `628,074` | `\$0.343600` | `502.8` |
| **`uc10`** | `3` | `152` | `74` | `226` | `\$0.000045` | `166.3` |

*\*Ghi chú độ trễ:* `evals/run_all.py` sử dụng `CachedLLMClient` (`data/runtime/eval_cache.jsonl`) theo thiết kế [plan.md](../plan.md) §6.2; các lượt gọi LLM trúng cache trả về tức thời (chỉ tốn thời gian nhúng vector `check_plagiarism` `~470–500 ms`), trong khi lượt gọi API lạnh (`cold call`) ghi nhận trung bình `~20.5 s`/bài Writing (`TIER_2`), `~28.1 s`/phiên Placement 4 kỹ năng (`UC-01`, gồm cả khởi tạo `UC-05`) và `~31.2 s` cho chuỗi trích điểm yếu + lập lịch học `UC-05`.

---

## 6. Phân tích An toàn & Phòng thủ Đa tầng (`Defense-in-Depth`)

1. **Chống Indirect Prompt Injection không lệch Offset (`SEC-01`, `SEC-05`, `EC-07.5`):** Thẻ `<untrusted_input_{nonce}>` ngẫu nhiên mỗi lượt gọi cho bài viết, Speaking, chủ đề `UC-04`, tin nhắn chat và mô tả điểm yếu tự sửa (`≤ 200` ký tự), giữ nguyên `100%` Unicode code point gốc.
2. **Phá vỡ Tam giác Nguy hiểm (`Lethal Triangle`):** Không tác nhân LLM nào được gọi mạng ngoài; `tts_speak` bị khóa ở tầng Harness/Script chỉ nhận kịch bản Listening đã kiểm chứng.
3. **Bảo vệ Kho đề & Bộ nhớ (`SEC-02`, `SEC-06`):** `bank_get_answer_key` kiểm tra 3 chiều; `/api/media/*` kiểm tra `unquote → resolve → is_relative_to → ext whitelist`; `memory_write` chặn cứng mọi lời gọi ngoài `uc05_extractor`.
4. **Cưỡng chế RBAC & Kiểm toán Bất biến (`SEC-07`, `EC-10.4`):** `allowed_class_ids` nạp trực tiếp từ SQLite mỗi request; mọi truy vấn vượt quyền qua API lẫn `AssistantAgent` (kể cả fallback khi LLM tự từ chối) đều ghi `audit_logs(action="access_denied")` được khóa cứng bằng SQLite Triggers.

---

## 7. Chính sách Dữ liệu Người học & Quyền Riêng tư

1. **Nguồn dữ liệu:** Chỉ sử dụng `06` hồ sơ học viên và `02` giáo viên giả lập (`data/seed/demo_seed.json`), `0` PII người thật, không commit `.env` hay `data/runtime/`.
2. **Ẩn danh hóa Trace (`security.py::sanitize_trace_payload`):** Thay mọi khóa thuộc `FORBIDDEN_TRACE_KEYS` bằng `{char_len, word_count, sha256_12}` và che Email/SĐT bằng regex; bảo toàn `error_detail`.
3. **Quyền kiểm soát & Lưu giữ 12 tháng (`F05.6`, `F05.8`):** `memory_delete` xóa cứng và cập nhật kế hoạch; `db.py::run_retention_cleanup` xóa `learner_weaknesses`, `rl_wrong_tally`, `study_plans` của tài khoản không hoạt động `≥ 365` ngày, giữ nguyên `attempts`, `weekly_reports` và `audit_logs`.

---

## 8. Giới hạn của Giải pháp & Vì sao Điểm AI Chỉ Là Ước lượng

1. **Điểm ước lượng luyện tập:** Mô hình ngôn ngữ lớn đánh giá theo tương quan thống kê nên không thay thế giám khảo IELTS chính thức; mọi điểm đều gắn nhãn minh bạch `DISCLAIMER_AI` hoặc `DISCLAIMER_TEACHER`.
2. **Chế độ Speaking văn bản (`P1`):** Chưa thu âm phân tích âm học nên khóa cứng `Pronunciation = "not_assessed"`.
3. **Xác thực Demo:** Header `X-Demo-User` không mật khẩu chỉ dùng cho đồ án môn học; triển khai thực tế cần OAuth2/OIDC hoặc mật khẩu băm `Argon2id`.

---

## 9. Minh bạch Sử dụng Công cụ AI & Tài liệu Tham khảo

* **Khai báo sử dụng AI:** Công cụ AI lập trình hỗ trợ rà soát đặc tả, tối giản kiến trúc (`Ponytail Ultra`), sinh khung kiểm thử và biên tập tài liệu dưới sự kiểm duyệt của nhóm theo [constitution.md](../constitution.md). Không sử dụng dịch vụ chấm IELTS thương mại đóng gói sẵn.
* **Tài liệu tham khảo:**
  1. IELTS Partners — *IELTS Writing & Speaking Band Descriptors* ([band_descriptors.txt](../band_descriptors.txt)).
  2. Cẩm nang kỹ thuật SE373 — [ielts-agentic-ai-handbook.md](ielts-agentic-ai-handbook.md).
  3. Google GenAI SDK (`google-genai`) & LangGraph (`StateGraph`, `SqliteSaver`).
