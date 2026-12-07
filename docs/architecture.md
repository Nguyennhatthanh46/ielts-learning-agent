# KIẾN TRÚC HỆ THỐNG & BÁO CÁO KỸ THUẬT (`ARCHITECTURE & TECHNICAL REPORT`)
## HỆ THỐNG IELTS LEARNING AGENT (ACADEMIC)

> Tài liệu này đặc tả kiến trúc tổng thể theo nguyên lý **`Agent = Model + Harness`** kết hợp tư duy tối giản — chặt chẽ (**`Ponytail Ultra`**), giải trình các quyết định điều phối trọng yếu và ánh xạ đầy đủ **09 mục bắt buộc của Báo cáo Kỹ thuật** theo [spec.md](file:///d:/ILA/spec.md) (Phần 7, mục 2) và [plan.md](file:///d:/ILA/plan.md). Số liệu thực nghiệm tại Mục 5 được cập nhật từ kết quả chạy `python -m evals.run_all`.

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
Theo Nguyên lý Mức tự chủ tối thiểu trong [docs/ielts-agentic-ai-handbook.md](file:///d:/ILA/docs/ielts-agentic-ai-handbook.md) (§1.2 & §7.2) và tiêu chí tối giản cho đồ án môn học:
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

*(Số liệu thực nghiệm điền sau `T21` từ kết quả `python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --live`)*:
* **Bảng 5.1 — Kết quả Nghiệm thu theo Từng Use Case (`v2_harness_enhanced`):** Độ chính xác `±1.0` (`UC-01`), MAE / `±0.5` / `±1.0` / QWK (`UC-02`, `UC-03`), `100%` `quote` & `descriptor_refs`, Precision/Recall đạo văn & lạc đề, bắt câu bẫy / loại nhầm (`UC-04`), tỉ lệ giờ `≥ 70%` & `0%` trùng bộ nhớ (`UC-05`), `100%` chặn vượt quyền (`UC-10`, `SEC-01..07`), token/USD/độ trễ.
* **Bảng 5.2 — Đánh giá Hồi quy (`v1_baseline` vs `v2_harness_enhanced`):** Đối sánh `v1` (không `<sentence_index>`, không CSV Task 1, không `vn_error_notes`, `max_retries = 0`) và `v2` (tiền tố tĩnh Prompt Caching, `<sentence_index>`, CSV Task 1, `vn_error_notes`, tự định vị Unicode quote và `BoundedSelfCorrection <= 2`).
* **Bảng 5.3 — Đối sánh Chấm đơn (`UC-02`) và Hội đồng (`UC-07`) trên Benchmark Writing (`30` bài):** So sánh `MAE_single` vs `MAE_council`, `±0.5`, `±1.0`, `QWK`, tỉ lệ gọi Moderator, tổng token, chi phí và độ trễ.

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

* **Khai báo sử dụng AI:** Công cụ AI lập trình hỗ trợ rà soát đặc tả, tối giản kiến trúc (`Ponytail Ultra`), sinh khung kiểm thử và biên tập tài liệu dưới sự kiểm duyệt của nhóm theo [constitution.md](file:///d:/ILA/constitution.md). Không sử dụng dịch vụ chấm IELTS thương mại đóng gói sẵn.
* **Tài liệu tham khảo:**
  1. IELTS Partners — *IELTS Writing & Speaking Band Descriptors* ([band_descriptors.txt](file:///d:/ILA/band_descriptors.txt)).
  2. Cẩm nang kỹ thuật SE373 — [docs/ielts-agentic-ai-handbook.md](file:///d:/ILA/docs/ielts-agentic-ai-handbook.md).
  3. Google GenAI SDK (`google-genai`) & LangGraph (`StateGraph`, `SqliteSaver`).
