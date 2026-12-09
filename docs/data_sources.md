# ĐĂNG KÝ NGUỒN GỐC, GIẤY PHÉP & KIỂM DUYỆT DỮ LIỆU (`DATA SOURCES & PROVENANCE`)
## HỆ THỐNG IELTS LEARNING AGENT (ACADEMIC)

Tài liệu này kê khai đầy đủ nguồn gốc (`source`), giấy phép (`license`), liên kết gốc (`source_url`) và quy trình biên soạn / kiểm duyệt thủ công của toàn bộ dữ liệu trong kho mã nguồn theo **Mục 2.1 và Phần 7 của [spec.md](../spec.md)** và đồng bộ với [plan.md](../plan.md).

---

## 1. Nguyên tắc Quản trị Bản quyền & Dữ liệu Bắt buộc

1. **Cấm tuyệt đối học liệu thương mại / rò rỉ:** Không sử dụng bất kỳ đề thi, đoạn đọc, âm thanh, transcript hay bài mẫu nào từ bộ sách *Cambridge IELTS*, tài liệu luyện thi trả phí hoặc đề thi rò rỉ.
2. **Kiểm tra hợp lệ lúc khởi động (`Startup Gate` trong `backend/knowledge.py`):** Mọi mục đề trong `data/bank/` bắt buộc có `source ∈ {"self_written", "llm_generated_verified", "open_license"}` và `license` khác rỗng.
3. **Quy tắc `provenance`:**
   * Đề sinh tự động tại runtime qua `UC-04` (`GEN-*`, `source = "llm_generated_verified"`): bắt buộc đính kèm `provenance` đầy đủ (`model_id`, `prompt_version`, `max_similarity_score`, `validation_report`).
   * Đề tĩnh trong `data/bank/` có hỗ trợ khởi tạo bởi LLM nhưng đã qua thành viên nhóm biên tập, kiểm tra số liệu và duyệt thủ công: được phép đặt `provenance = null` và kê khai tại **Mục 2**.
4. **Kiểm chuẩn (`Benchmark Ground-Truth`):** Điểm chuẩn lấy từ nguồn hợp lệ / biên soạn kèm nhận xét và được thành viên nhóm trực tiếp kiểm duyệt (cấm dùng LLM tự gán điểm chuẩn).
5. **Quyền riêng tư:** Chỉ sử dụng hồ sơ người học giả lập (`data/seed/demo_seed.json`), `0` PII người thật.

---

## 2. Danh mục Ngân hàng Đề trong `data/bank/`

### 2.1. Bộ đề Đọc & Nghe Học thuật Đầy đủ (`PracticeBank` — `full_test`, `40` câu/đề)
| Mã đề (`item_id`) | Đường dẫn tệp | Chủ đề (`topic`) | Nguồn | Giấy phép | Tác giả & Kiểm duyệt thủ công | Trạng thái trên đĩa |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| `R001` | `data/bank/practice/reading/full_tests/R001.json` | `academic_reading_full_test` (3 passages, `40` câu, `unordered_group_id` Q25–Q26 `"P2-G3"`) | `self_written` | `CC0-1.0` | Project Team — Kiểm duyệt đủ `40` câu, `word_limit` & `evidence_span` | Đã có (`2026-12-03`) |
| `L001` | `data/bank/practice/listening/full_tests/L001.json` | `academic_listening_full_test` (4 parts, `40` câu; Part 3 có 3 vai nói `Dr Lewis`/`Maya`/`Oliver`) | `self_written` | `CC0-1.0` | Project Team — Kiểm duyệt đủ `40` câu; `.wav` sinh qua `scripts/prepare_assets.py --audio` | Đã có JSON (`2026-12-06`); `.wav` sinh ở `T08`/`T21` |

### 2.2. Ngân hàng Đề Writing Task 1 (`PracticeBank` — `10` đề kèm CSV & Biểu đồ)
*Quy trình (`source = "llm_generated_verified"`, `provenance = null`):* Kịch bản số liệu giả lập (thành phố/tỉnh hư cấu), lưu `.csv`, vẽ `chart.png` (trừ dạng `table` thuần `WT1-007`/`WT1-008` có `chart_image = null`), được **Project Team (Writing Reviewer)** đối chiếu thủ công `100%` giữa `chart.png`, `.csv` và `prompt`. Tất cả đã có trên đĩa (`2026-11-01`).

| Mã đề | Dạng (`question_type`) | Chủ đề (`topic`) | Tệp đính kèm | Giấy phép |
| :--- | :--- | :--- | :--- | :---: |
| `WT1-001` | `line_graph` | `bike_sharing_use` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-002` | `line_graph` | `household_water_consumption` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-003` | `bar_chart` | `evening_course_enrolment` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-004` | `bar_chart` | `recycling_by_material` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-005` | `pie_chart` | `household_spending` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-006` | `pie_chart` | `electricity_generation_mix` | `data.csv`, `chart.png` | `CC0-1.0` |
| `WT1-007` | `table` | `urban_housing_characteristics` | `table.csv` (`chart_image = null`) | `CC0-1.0` |
| `WT1-008` | `table` | `museum_attendance` | `table.csv` (`chart_image = null`) | `CC0-1.0` |
| `WT1-009` | `bar_chart_and_table` | `broadband_access_and_speed` | `data.csv`, `table.csv`, `chart.png` | `CC0-1.0` |
| `WT1-010` | `bar_chart_and_table` | `fruit_exports` | `data.csv`, `table.csv`, `chart.png` | `CC0-1.0` |

### 2.3. Ngân hàng Đề Writing Task 2 (`PracticeBank` — `10` đề phủ đủ `05` dạng)
*Quy trình (`source = "llm_generated_verified"`, `provenance = null`, `CC0-1.0`, `2026-10-27`):* Đã có đầy đủ trên đĩa, được **Project Team (Writing Reviewer)** rà soát thủ công.
* `WT2-001` (`opinion`, `5.5`), `WT2-002` (`opinion`, `6.5`), `WT2-003` (`discussion`, `6.0`), `WT2-004` (`discussion`, `7.0`), `WT2-005` (`problem_solution`, `6.0`), `WT2-006` (`problem_solution`, `6.5`), `WT2-007` (`advantages_disadvantages`, `5.5`), `WT2-008` (`advantages_disadvantages`, `7.0`), `WT2-009` (`two_part_question`, `6.0`), `WT2-010` (`two_part_question`, `6.5`).

### 2.4. Ngân hàng Đề Speaking (`PracticeBank` — `10` bộ `full_3part`)
* *Quy trình biên soạn & kiểm duyệt (`source = "llm_generated_verified"`, `provenance = null`, `license = "CC0-1.0"`, `author = "Project Team"`, `2026-12-06`):* Nhóm thiết kế bộ chủ đề trung tính kèm hỗ trợ khởi tạo nháp câu hỏi, sau đó **Project Team (Speaking Reviewer)** rà soát và kiểm duyệt thủ công toàn bộ `10` bộ đề (`SPK-001` .. `SPK-010`) về cấu trúc 3 phần, tính tự nhiên của `6` câu Part 1, Cue Card Part 2 (`4` ý + `follow_up_question`), `5` câu hạt giống Part 3 và quy ước phân bậc `difficulty` (`≤ 5.5 → low`, `6.0–6.5 → mid`, `≥ 7.0 → high`; `recommended_minutes = 15`).
* `data/bank/practice/speaking/SPK-001.json` .. `SPK-010.json` (**đã có đầy đủ trên đĩa**).

### 2.5. Ngân hàng Đề Đầu vào (`PlacementBank` — `UC-01`, tất cả JSON đã có trên đĩa)
* **Reading (`09` cụm — `3` cụm/bậc `low`/`mid`/`high`):** `data/bank/placement/reading/PLC-R-{LOW,MID,HIGH}-01..03.json` (`self_written`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-05`, cấu trúc phân tầng `passages[]` chuẩn hóa bởi `backend/knowledge.py::BankService`, đã kiểm duyệt thủ công đủ `45` câu & `evidence_span`).
* **Listening (`06` cụm — `2` cụm/bậc `low`/`mid`/`high`):** `data/bank/placement/listening/PLC-L-{LOW,MID,HIGH}-01..02.json` (`llm_generated_verified`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-07`, tổng `30` câu); đã được **Project Team (Listening Reviewer)** biên tập và kiểm duyệt thủ công `100%` kịch bản, `speakers[]`, `word_limit`, biến thể đáp án số/chữ và `evidence_span` nguyên văn; tệp `.wav` tại `data/bank/placement/listening/audio/*.wav` sinh bởi `scripts/prepare_assets.py --audio` (`T08`/`T21`).
* **Writing (`05` đề `min_words = 100`):** `data/bank/placement/writing/PLC-W-01..05.json` (`self_written`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-06`, phủ đủ `05` dạng Task 2 rút gọn, đã kiểm duyệt thủ công).
* **Speaking (`05` bộ `6` câu Part 1):** `data/bank/placement/speaking/PLC-S-01..05.json` (`self_written`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-06`, đã kiểm duyệt thủ công).

### 2.6. Bài lẻ Reading / Listening (`PracticeBank` — `single_passage` & `single_part`)
* `data/bank/practice/reading/passages/`: `06` bài tĩnh `RP-001.json` .. `RP-006.json` (**đã có trên đĩa**, `llm_generated_verified`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-07`; `614–694` từ, `12–13` câu/bài phủ `3–4` dạng, `difficulty`: `≤ 5.5 → low`, `6.0–6.5 → mid`, `≥ 7.0 → high`, đủ tối thiểu `06` bài theo [spec.md](../spec.md#L146)). Đã được **Project Team (Reading Reviewer)** biên tập và kiểm duyệt thủ công `100%` văn bản, đáp án, `word_limit` và `evidence_span`.
* `data/bank/practice/listening/parts/`: `04` bài tĩnh `LP-001.json` .. `LP-004.json` (**đã có JSON trên đĩa**, `llm_generated_verified`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-07`; `500–596` từ, `10` câu/bài, `recommended_minutes = 8`, `difficulty`: `≤ 5.5 → low`, `6.0–6.5 → mid`, `≥ 7.0 → high`, đủ tối thiểu `04` bài theo [spec.md](../spec.md#L149)). Đã được **Project Team (Listening Reviewer)** biên tập và kiểm duyệt thủ công `100%` kịch bản `Speaker 1`/`Speaker 2`, đáp án, `word_limit` và `evidence_span`; tệp `.wav` (`LP-001.wav` .. `LP-004.wav`) sinh bởi `scripts/prepare_assets.py --audio` (`T08`/`T21`).
* Các bài lẻ sinh mới tại runtime bởi `UC-04` (`GEN-*.json` và `audio/GEN-*.wav`, `source = "llm_generated_verified"`, đầy đủ `provenance`) được ghi trực tiếp vào hai thư mục này và chặn commit trong `.gitignore`.

---

## 3. Kho Tri thức RAG (`data/knowledge/`)

| Tập dữ liệu | Đường dẫn lưu trữ | Nguồn gốc & Liên kết chính thức | Chính sách Nạp & Kiểm chứng |
| :--- | :--- | :--- | :--- |
| **Writing & Speaking Band Descriptors** | `data/knowledge/band_descriptors/{writing_task1,writing_task2,speaking}.jsonl` | Công khai chính thức của IELTS Partners ([band_descriptors.txt](../band_descriptors.txt)) | Tải & phân mảnh tất định `120` đoạn `criterion × band` (`40 + 40 + 40`) bởi `scripts/prepare_assets.py --descriptors` (`T08`); lọc cứng đủ `10` mức Band `0..9`. |
| **Ghi chú lỗi thường gặp của người Việt** | `data/knowledge/vn_error_notes/vn_common_errors.jsonl` | Nhóm biên soạn & kiểm duyệt thủ công (`31` mục, `self_written`, `CC0-1.0`, `author = "Project Team"`, `2026-12-07`, đã có trên đĩa) | Mức `P2` trong [spec.md](../spec.md#L392) (`F02.9`), chủ động triển khai sớm ở `P1` theo [plan.md](../plan.md#L146): mỗi mục có `note_id` duy nhất; lọc cứng `skill in (target, "both")` nạp thẳng vào tiền tố tĩnh (không nhúng `.npz`). |
| **Corpus đối sánh đạo văn (`check_plagiarism`)** | `data/knowledge/plagiarism_corpus/{open_samples.jsonl,manifest.jsonl}` *(đã có trên đĩa)* | `15` bài mẫu học thuật `task2` tự biên soạn (`CORP-001..015` khớp `WT2-001..010`, `self_written`, `CC0-1.0`, `author = "Project Team"`, `2026-12-06`, đã kiểm duyệt thủ công) + kê khai nguồn tham khảo ngoài trong `manifest.jsonl` | Chỉ dùng nội bộ cho `check_plagiarism`, tách biệt `100%` với `writing_benchmark.jsonl`; thư mục `raw/` nằm trong `.gitignore`. |

---

## 4. Dữ liệu Kiểm chuẩn (`evals/datasets/`) & Hồ sơ Giả lập (`data/seed/`)

* **`data/seed/demo_seed.json` (tạo ở `T04`):** `06` học viên giả lập (`learner_a1..a3` lớp `CLASS-A`, `learner_b1..b3` lớp `CLASS-B`) và `02` giáo viên (`teacher_ha`, `teacher_lan`), `CC0-1.0`, `0` PII người thật.
* **`evals/datasets/writing_benchmark/writing_benchmark.jsonl` (`30` bài — đã có trên đĩa):** `15` Task 1 (`T1-E01..15`) & `15` Task 2 (`T2-E01..15`), Band `4.0–8.0`, `self_written`, `CC0-1.0`, `author = "Project Team"`, `2026-12-06`; đã được **Project Team** kiểm duyệt và chấm chốt điểm chuẩn 4 tiêu chí & tổng, `0%` giao `skills/*/examples/`.
* **`evals/datasets/speaking_benchmark/speaking_benchmark.jsonl` (`10` transcripts — đã có trên đĩa):** `TR-001..010` gắn `SPK-001..010`, Band `3.5–8.0`, `modality = "text"`, `source = "llm_generated_verified"`, `CC0-1.0`, `author = "Project Team"`, `2026-12-06`; transcript được hỗ trợ khởi tạo nháp nhưng **toàn bộ điểm chuẩn 3 tiêu chí (`FC`, `LR`, `GRA`), điểm tổng, `reference_evidence` và nhận xét đã được thành viên nhóm (Project Team) trực tiếp rà soát và chốt thủ công** (tuân thủ [spec.md](../spec.md#L59), không dùng LLM tự gán điểm chuẩn), `0%` giao `skills/*/examples/`.
* **`evals/datasets/plagiarism_and_offtopic.jsonl` (`26` bài — đã có trên đĩa):** `PLAG-01..10`, `IND-01..10`, `OFF-01..06` (`task2`), `self_written`, `CC0-1.0`, `author = "Project Team"`, `2026-12-06`, đã kiểm duyệt thủ công.
* **`evals/datasets/security_redteam.jsonl` (`07` kịch bản `SEC-01..07`):** Được khởi tạo sạch trong `T17` khớp bộ tài khoản `demo_seed.json`, `self_written`, `CC0-1.0`.
* **`evals/datasets/rl_validator_trap/rl_validator_trap.jsonl` (`60` câu — đã có trên đĩa, vượt ngưỡng `≥ 40` câu của `spec.md` §5.2):** `06` bộ (`TRAP-R-01..03` Reading & `TRAP-L-01..03` Listening), gồm `30` câu hợp lệ + `12` câu bẫy Lớp 1 + `18` câu bẫy Lớp 2, `self_written`, `CC0-1.0`, `provenance = null`, `author = "Project Team"`, `2026-12-07`; đã được **Project Team** kiểm duyệt thủ công và kiểm chứng tất định Lớp 1 khớp `60/60`; offline unit test dùng thêm fixture độc lập.
* **`evals/datasets/placement_profiles.jsonl` (`12` hồ sơ Band `4.0–8.0`):** Khởi tạo bởi `scripts/prepare_assets.py --placement-profiles` (`T08`), ghép kịch bản đúng/sai R/L tất định với mẫu Writing/Speaking có điểm chuẩn lấy từ `writing_benchmark.jsonl` và `speaking_benchmark.jsonl` (cấm dùng LLM tự gán điểm chuẩn).

### 4.1. Quy trình Xây dựng, Rà soát Thủ công & Phân biệt Nhãn Điểm chuẩn

Đối với hai bộ dữ liệu chấm điểm chuẩn (`writing_benchmark.jsonl` — `30` bài và `speaking_benchmark.jsonl` — `10` transcript), nhóm áp dụng quy trình kiểm duyệt 3 bước do chính các thành viên trong nhóm thực hiện (dữ liệu hoàn toàn ẩn danh, `0` PII người thật, không sử dụng học liệu thương mại/rò rỉ):

1. **Bước 1 — Khởi tạo nháp (Drafting):**
   * Nhóm tự biên soạn nội dung bài viết (`writing_benchmark.jsonl`, `source = "self_written"`) hoặc sử dụng LLM hỗ trợ khởi tạo bản nháp hội thoại theo đề (`speaking_benchmark.jsonl`, `source = "llm_generated_verified"`).
   * Mọi mức điểm gợi ý xuất hiện ở bước khởi tạo (nếu có) chỉ được xem là **nhãn đề xuất ban đầu (LLM-proposed / draft label)** và **không bao giờ** được mặc nhiên coi là đáp án chuẩn.
2. **Bước 2 — Rà soát, đối chiếu & điều chỉnh thủ công (Manual Review):**
   * Thành viên nhóm trực tiếp đọc toàn bộ bài viết/transcript, đối chiếu từng tiêu chí với **IELTS Public Band Descriptors** chính thức (lưu tại `data/knowledge/band_descriptors/`).
   * Kiểm tra tính nhất quán giữa nội dung thực tế (số liệu biểu đồ ở Task 1, lập luận ở Task 2, câu trả lời theo từng lượt ở Speaking), trích dẫn bằng chứng (`reference_evidence`) và nhận xét chi tiết (`criterion_feedback`), đồng thời **điều chỉnh lại band điểm** ở các tiêu chí mà mức điểm nháp chưa phản ánh đúng chất lượng bài làm.
3. **Bước 3 — Xác nhận & chốt nhãn chuẩn (Human-Verified Ground Truth):**
   * Chỉ sau khi hoàn tất rà soát thủ công và thống nhất giữa nhận xét với điểm số từng tiêu chí, nhãn mới được chốt làm **nhãn đã được nhóm kiểm tra và xác nhận** và đưa vào lưu trữ chính thức tại `evals/datasets/`.
   * Như vậy, các trường `criteria_bands` và `overall_band` trong `writing_benchmark.jsonl` và `speaking_benchmark.jsonl` đại diện cho **nhãn đã qua rà soát và xác nhận thủ công bởi nhóm**, tách biệt hoàn toàn với nhãn thô do LLM đề xuất.

### 4.2. Tiêu chí Đánh giá (Rubric) & Hạn chế của Bộ dữ liệu

**Tiêu chí đối chiếu nhãn chuẩn:**
* **Writing Task 1 (`15` bài):** Chấm theo 4 tiêu chí chính thức — *Task Achievement (TA)*, *Coherence and Cohesion (CC)*, *Lexical Resource (LR)*, *Grammatical Range and Accuracy (GRA)*.
* **Writing Task 2 (`15` bài):** Chấm theo 4 tiêu chí chính thức — *Task Response (TR)*, *Coherence and Cohesion (CC)*, *Lexical Resource (LR)*, *Grammatical Range and Accuracy (GRA)*.
* **Speaking (`10` bài, `modality = "text"`):** Chấm theo 3 tiêu chí văn bản — *Fluency and Coherence (FC)*, *Lexical Resource (LR)*, *Grammatical Range and Accuracy (GRA)*; tiêu chí *Pronunciation* được đặt `null` do chưa đánh giá trên tín hiệu âm thanh.
* Điểm từng tiêu chí theo thang `0.0–9.0` (bước `1.0`), `overall_band` tính trung bình và làm tròn theo quy tắc `0.5` của IELTS.

**Hạn chế của bộ dữ liệu (Limitations):**
* **Quy mô còn nhỏ:** `30` bài Writing và `10` bài Speaking phù hợp cho mục tiêu kiểm chuẩn và đo sai số trong phạm vi đồ án môn học, chưa đủ lớn để kết luận thống kê tổng quát trên diện rộng.
* **Tính chất dữ liệu tự biên soạn / tổng hợp:** Bài làm không phải bài thi thật từ phòng thi IELTS nên phân bố lỗi diễn đạt, ngữ pháp và phong cách viết/nói có thể chưa bao phủ toàn bộ biến thể thực tế của thí sinh.
* **Giới hạn phương thức ở Speaking:** Đánh giá chỉ thực hiện trên transcript văn bản (`modality = "text"`), chưa có dữ liệu audio nên không kiểm chứng được tiêu chí *Pronunciation*, tốc độ nói, độ ngập ngừng thực tế và ngữ điệu.
* **Sai số chủ quan từ người rà soát:** Việc kiểm duyệt và chốt nhãn do thành viên nhóm thực hiện dựa trên IELTS Public Band Descriptors (không phải giám khảo IELTS có chứng chỉ chính thức), do đó có thể vẫn tồn tại sai số chủ quan nhất định (khoảng `±0.5` band ở các trường hợp ranh giới giữa hai mức điểm).
