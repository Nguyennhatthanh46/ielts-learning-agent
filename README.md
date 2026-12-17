---
title: IELTS Learning Agent
emoji: 🎓
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
---

# IELTS Learning Agent (ILA)

ILA là ứng dụng tự luyện IELTS Academic 4 kỹ năng cho đồ án môn SE373 (Agentic AI), phạm vi `P1`. Dự án kết hợp mô hình ngôn ngữ với lớp kiểm soát viết bằng code (theo hướng `Agent = Model + Harness`) và chạy trực tiếp trên máy cá nhân trong một tiến trình duy nhất, không cần Docker.

> Lưu ý: Điểm do AI chấm chỉ mang tính tham khảo để luyện tập, không thay thế điểm thi IELTS chính thức (trừ bài đã được giáo viên xác nhận sang trạng thái `teacher_verified`). Ứng dụng dùng cơ chế đăng nhập mẫu qua header `X-Demo-User` với hồ sơ học viên giả lập, không chứa thông tin cá nhân thật.

## Tính năng chính (`P1`)

| Mã | Chức năng | Cách xử lý |
| :-: | :--- | :--- |
| `UC-01` | Kiểm tra đầu vào thích ứng 4 kỹ năng (điều chỉnh độ khó theo `Anchor-Shift`, tối đa 30 câu Reading/Listening) | Máy trạng thái viết bằng Python (`placement_sessions`) |
| `UC-02` | Chấm Writing Task 1 và Task 2 theo Band Descriptors, kèm ghi chú lỗi phổ biến của người Việt (`vn_error_notes`) và vị trí trích dẫn `[start_char, end_char]` | Quy trình xử lý tuần tự bằng Python, tự kiểm tra và sửa tối đa 2 lần |
| `UC-03` | Thi thử Speaking 3 phần qua văn bản (không chấm phát âm, `Pronunciation = not_assessed`), có câu hỏi đào sâu ở Part 3 | Luồng hội thoại lưu trạng thái theo từng lượt (`speaking_sessions`) |
| `UC-04` | Tạo đề lẻ Reading/Listening có kiểm tra 2 bước (kiểm tra quy tắc và giải thử độc lập), kèm giọng đọc TTS và chấm đáp án cố định cho bài lẻ (`single`) lẫn đề đủ 40 câu (`full_test`) | Vòng lặp Python (tạo lại tối đa 3 lần) kết hợp bộ chấm tự động cố định |
| `UC-05` | Theo dõi điểm yếu dài hạn có dẫn chứng (chuyển từ `active` sang `improving` rồi `resolved`) và lập kế hoạch học tuần (dành ít nhất 70% thời lượng cho 3 điểm yếu lớn nhất) | Xử lý theo sự kiện và chờ người học duyệt kế hoạch |
| `UC-07` | Hội đồng 2 giám khảo chấm độc lập (một chấm tổng thể, một chấm chi tiết) và trọng tài phân xử khi lệch điểm | Chạy song song qua `ThreadPoolExecutor(max_workers=2)` với luật chuyển tiếp cố định |
| `UC-10` | Báo cáo tiến độ tuần, hàng đợi để giáo viên duyệt điểm (`Approve`, `Override`, `Reject`) và báo cáo lớp | `LangGraph` `StateGraph` cùng `SqliteSaver` hỗ trợ tạm dừng (`interrupt`) và tiếp tục (`resume`) |
| `Chat` | Trợ lý hỏi đáp về tiến độ, điểm yếu và kho đề theo đúng quyền người dùng | Vòng lặp suy luận tối đa 5 bước (`max_iterations = 5`) với 4 công cụ chỉ đọc |

## Kiến trúc và công nghệ

Để hạn chế việc AI tính sai số liệu hoặc truy cập vượt quyền, dự án tách phần tính toán và kiểm soát ra khỏi mô hình ngôn ngữ (lớp Harness) theo ba nhóm việc:

1. Tính toán và đối chiếu cố định: việc đếm từ, làm tròn điểm IELTS bằng `Decimal`, chấm bài Reading/Listening, khớp vị trí trích dẫn `[start_char, end_char]` theo chuẩn Unicode, kiểm tra tổng giờ học và đối chiếu số liệu báo cáo đều chạy bằng code trong `backend/deterministic.py` và đồng bộ với `frontend/src/textParity.ts`.
2. Phân quyền và ghi nhật ký: mọi thao tác đều đi qua `ToolGateway` (15 công cụ ở phạm vi `P1`). Quyền của người dùng (`ActorContext`) được đọc lại từ SQLite trên từng yêu cầu. Đáp án (`answer_key`) và lời thoại bài nghe được khóa 3 chiều để không bị lộ ra ngoài, còn bảng `audit_logs` được bảo vệ bằng SQLite Triggers để chỉ ghi thêm, không sửa hay xóa được.
3. Bảo vệ đầu vào và tự sửa lỗi: bài làm của người học được bọc trong thẻ XML có mã ngẫu nhiên (`<untrusted_input_{nonce}>`, giữ nguyên vị trí ký tự) để tránh bị chèn lệnh ẩn. Khi AI trả kết quả sai định dạng, hệ thống chỉ cho tự sửa tối đa 2 lần và luôn lọc bỏ thông tin nhạy cảm trước khi lưu nhật ký chạy.

Công nghệ sử dụng:

* Backend: Python `3.11+`, FastAPI (các route `def` đồng bộ), Pydantic v2, SQLAlchemy `2.0`, SQLite chế độ WAL (`ila.db` và `uc10_checkpoints.db`), LangGraph cùng `SqliteSaver`, `google-genai>=2.25.0`, `numpy` (lưu chỉ mục vector trên RAM bằng file `.npz`).
* Frontend: Node `20+`, React `18`, TypeScript, Vite, Tailwind CSS, Vitest.
* Các model Gemini mặc định (khai báo trong [.env.example](.env.example)): `gemini-3.5-flash-lite` (`TIER_1`), `gemini-3.8-flash` (`TIER_2`), `gemini-embedding-2` (`dim=768`), `gemini-3.8-flash-lite-tts` (TTS).

## Cấu trúc mã nguồn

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
├── docs/                     # architecture.md, data_sources.md, team_roles.md, testing_workflow.md
└── AGENTS.md                 # Quy ước cấu trúc, lệnh kiểm thử và ranh giới SDD cho Coding Agents
```

## Cài đặt và chạy thử

### Yêu cầu môi trường
* Python `3.11+` và Node.js `20+`.
* Khóa API (`GEMINI_API_KEY` hoặc `GROQ_API_KEY`): chỉ cần khi bạn chạy ứng dụng thật, tạo file nghe và chỉ mục tìm kiếm, hoặc chạy kiểm thử gọi API (`live_api`, `--live`). Toàn bộ kiểm thử offline đều dùng `FakeLLMClient` nên không tốn lượt gọi API.

### Bước 1: Tạo file cấu hình
```powershell
Copy-Item .env.example .env   # Linux/macOS: cp .env.example .env
```
Mở `.env` và điền `GEMINI_API_KEY`. Các biến chọn model (`TIER_1_MODEL_ID`, `TIER_2_MODEL_ID`, `EMBEDDING_MODEL_ID`, `EMBEDDING_DIM`, `TTS_MODEL_ID`) giữ nguyên theo [.env.example](.env.example).

**Dùng Groq thay Gemini.** Lấy khóa tại https://console.groq.com/keys rồi điền vào `.env`:
```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
TIER_1_MODEL_ID=openai/gpt-oss-20b
TIER_2_MODEL_ID=openai/gpt-oss-120b
TIER_1_INPUT_PRICE_PER_1M=0.17
TIER_1_OUTPUT_PRICE_PER_1M=0.36
TIER_2_INPUT_PRICE_PER_1M=0.33
TIER_2_OUTPUT_PRICE_PER_1M=0.71
EMBEDDING_PROVIDER=hash
EMBEDDING_MODEL_ID=hash-ngram-v1
TTS_PROVIDER=groq
```
Groq không có API embeddings. Đặt `EMBEDDING_PROVIDER=hash` để chạy offline (chỉ bắt được sao chép gần nguyên văn), hoặc `EMBEDDING_PROVIDER=gemini` kèm `GEMINI_API_KEY` để so khớp ngữ nghĩa tốt hơn; khi đó giữ `EMBEDDING_MODEL_ID=gemini-embedding-2`. Nếu Groq từ chối định dạng JSON Schema, thêm `GROQ_RESPONSE_FORMAT=json_object`. Nếu bật `TTS_PROVIDER=groq` (`canopylabs/orpheus-v1-english`), lần đầu dùng bạn cần mở Groq Console Playground của model này để bấm chấp nhận điều khoản (*Accept Terms*). Sửa điểm yếu và báo cáo lớp cần có embedding hoạt động.

Sau khi đổi `EMBEDDING_PROVIDER` hoặc `EMBEDDING_MODEL_ID`, chạy lại `python scripts/prepare_assets.py --index`.

### Bước 2: Cài backend và chuẩn bị dữ liệu
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1    # Linux/macOS: source .venv/bin/activate
pip install -e .

# Xây chỉ mục vector chống đạo văn & trùng đề (kho đề, 14 file .wav & 120 Band Descriptors đã có sẵn trong repo)
python scripts/prepare_assets.py --index

# (Tùy chọn) Chỉ chạy đủ 4 cờ nếu bạn tự xóa/sửa kho đề hoặc muốn tải lại PDF IELTS gốc:
# python scripts/prepare_assets.py --descriptors --audio --index --placement-profiles
```

### Bước 3: Chạy ứng dụng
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

Khi khởi động, backend tự nạp sẵn các tài khoản mẫu từ `data/seed/demo_seed.json`. Bạn có thể đổi vai trò trực tiếp trên thanh `TopBar`:
* Học viên: `learner_a1`..`learner_a3` (`CLASS-A`), `learner_b1`..`learner_b3` (`CLASS-B`).
* Giáo viên: `teacher_ha` (`CLASS-A`), `teacher_lan` (`CLASS-B`).

### Lưu ý khi chạy Local & xử lý lỗi thường gặp
* **Báo *"Dịch vụ AI tạm thời gián đoạn"* khi chấm Hội đồng (`UC-07`) hoặc sinh đề (`UC-04`):** Khóa Gemini Free vào giờ cao điểm có thể phản hồi quá ngưỡng mặc định `45s` hoặc gặp `503 High Demand`. Bạn thêm `LLM_TIMEOUT_SECONDS=90` vào `.env` rồi khởi động lại backend (hoặc chuyển sang cấu hình `LLM_PROVIDER=groq` ở Bước 1). Bài viết đã nộp vẫn được giữ nguyên để bấm *"Thử chấm lại"*, không cần gõ lại.
* **Nộp bài Writing xong không hiện điểm Band mà báo *"Đang chờ giáo viên thẩm định điểm"*:** Đây là cơ chế bảo vệ của `UC-10` khi điểm nhảy bất thường (`≥ 1.5` band so với lịch sử), nghi vấn trùng bài mẫu (`≥ 0.80`) hoặc Hội đồng không đồng thuận. Đổi tài khoản góc phải trên sang **Cô Hà (Giáo viên)** để duyệt/sửa điểm thì học viên sẽ thấy điểm.
* **Nút *Tạm dừng* và chế độ Speaking (Micro + Văn bản):** Đồng hồ luyện tập chỉ mang tính tham khảo và lưu nháp (bấm *Tạm dừng* không khóa ô soạn thảo). Ở phần Speaking (`UC-03` và phỏng vấn đầu vào `UC-01`), bạn có thể bấm **Nói bằng Micro** để chuyển giọng nói thành chữ trực tiếp trên Chrome/Edge (hoặc gõ bàn phím) và bấm **Nghe câu hỏi** để nghe giọng giám khảo; điểm chấm dựa trên bản chép lời văn bản nên tiêu chí phát âm âm học vẫn gắn nhãn `Pronunciation = not_assessed`.
* **Nơi lưu dữ liệu chạy:** Cơ sở dữ liệu SQLite cục bộ nằm tại `data/runtime/ila.db` (tự khởi tạo khi chạy backend). Xóa thư mục `data/runtime/` sẽ reset dữ liệu về trạng thái tài khoản mẫu ban đầu (nhớ chạy lại `python scripts/prepare_assets.py --index` sau khi xóa).

## Triển khai miễn phí lên Hugging Face Spaces (Docker)

Repo đã có sẵn `Dockerfile` đa tầng (tự build React SPA vào `frontend/dist` và phục vụ chung qua FastAPI ở cổng `7860`):

1. Đăng nhập https://huggingface.co/new-space → đặt tên Space (ví dụ `ielts-learning-agent`), chọn **SDK: Docker** (*Blank*) và **Hardware: CPU basic (Free — 2 vCPU, 16 GB RAM)** → bấm **Create Space**.
2. Vào tab **Settings → Variables and secrets** của Space → bấm **New secret**: thêm `GEMINI_API_KEY` (khuyên dùng khóa gói Free, không gắn thẻ trả sau). *(Nếu dùng Groq thì thêm secret `GROQ_API_KEY` và các variable `LLM_PROVIDER=groq`, `EMBEDDING_PROVIDER=hash`, `EMBEDDING_MODEL_ID=hash-ngram-v1`).*
3. Đẩy mã nguồn từ máy lên Space (dùng Hugging Face Access Token quyền `Write` làm mật khẩu khi Git hỏi):
   ```powershell
   git remote add hf https://huggingface.co/spaces/<ten-tai-khoan-hf>/ielts-learning-agent
   git push hf main
   ```
4. Đợi Space build khoảng 2–3 phút chuyển sang **Running** là có link web độc lập toàn màn hình `https://<ten-tai-khoan-hf>-ielts-learning-agent.hf.space` (hỗ trợ đầy đủ HTTPS, Micro `Web Speech API` và Audio Listening).

## Kiểm thử và đánh giá

Bạn có thể chạy bộ kiểm thử backend offline mà không cần API key, hoặc chạy thêm kiểm thử gọi Gemini thật, kiểm tra frontend và bộ đánh giá so sánh giữa bản gốc (`v1`) với bản có lớp kiểm soát (`v2`).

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

## Nguồn dữ liệu và giấy phép

Toàn bộ đề luyện tập và tài liệu đều do nhóm tự viết, tạo bằng AI rồi kiểm duyệt thủ công, hoặc lấy từ nguồn mở hợp lệ (không dùng đề thương mại hay đề rò rỉ). Khi khởi động, `backend/knowledge.py` sẽ từ chối nạp bất kỳ mục nào thiếu trường `source` hoặc `license`. Xem chi tiết nguồn gốc và người duyệt tại [docs/data_sources.md](docs/data_sources.md).

| Tập dữ liệu | Vị trí | Quy mô | Nguồn và giấy phép |
| :--- | :--- | :--- | :--- |
| PlacementBank (`UC-01`) | `data/bank/placement/` | 9 bài Reading, 6 Listening, 5 Writing, 5 Speaking | `self_written` / `llm_generated_verified`, `CC0-1.0` |
| PracticeBank (`UC-02` đến `UC-07`) | `data/bank/practice/` | `R001` và `L001` (40 câu), 10 WT1 (kèm CSV/PNG), 10 WT2, 10 Speaking, 6 bài Reading, 4 phần Listening | `self_written` / `llm_generated_verified`, `CC0-1.0` |
| Band Descriptors | `data/knowledge/band_descriptors/` | 120 đoạn theo tiêu chí và band điểm (40 WT1, 40 WT2, 40 Speaking) | PDF công khai IELTS Partners ([band_descriptors.txt](band_descriptors.txt)), nạp qua `--descriptors` |
| Lỗi người Việt và dữ liệu đạo văn | `data/knowledge/{vn_error_notes,plagiarism_corpus}/` | 31 ghi chú lỗi người Việt (`vn_common_errors.jsonl`), 15 bài mẫu đạo văn | `self_written`, `CC0-1.0` |
| Bộ dữ liệu đánh giá và dữ liệu mẫu | `evals/datasets/`, `data/seed/demo_seed.json` | 30 Writing, 10 Speaking, 26 bài đạo văn và lạc đề, từ 40 câu bẫy Reading/Listening trở lên, 12 hồ sơ đầu vào, 7 kịch bản kiểm tra bảo mật (`SEC-01` đến `SEC-07`), 8 tài khoản mẫu | `self_written` / `llm_generated_verified`, `CC0-1.0`, không có dữ liệu cá nhân thật |

## Thành viên và phân công

Chi tiết phân công theo từng file và thứ tự công việc xem tại [docs/team_roles.md](docs/team_roles.md) và [tasks.md](tasks.md).

| Thành viên | Use Cases | Phần phụ trách chính |
| :--- | :--- | :--- |
| Lê Thiện | `UC-02`, `UC-10` | `llm.py`, `security.py`, `uc02_writing.py`, `uc10_report_review.py`, `TeacherPage.tsx`, bàn giao (`T21`) |
| Nguyễn Phước Thiện | `UC-03`, `UC-04` | `knowledge.py`, `prepare_assets.py`, `uc03_speaking.py`, `uc04_reading_listening.py`, giao diện Reading/Listening và Speaking |
| Nguyễn Nhật Thành | `UC-01` | `config.py`, `uc01_placement.py`, `app.py`, `PlacementPage.tsx`, `evals/` |
| Trần Khôi Nguyên | `UC-05` | `schemas.py`, `db.py` (SQLite, Triggers, seed và lưu trữ dữ liệu), `uc05_memory_plan.py`, `PlanProgressPage.tsx` |
| Hồ Văn Thành | `UC-07` | `deterministic.py` và `textParity.ts`, `skills/`, `harness.py` (Gateway, Tracer, Assistant), `uc07_council.py`, phụ trách chính Frontend (`components.tsx`, `api.ts`, `WritingPage.tsx`) |

## Tài liệu dự án

* [spec.md](spec.md): yêu cầu chức năng và cấu trúc dữ liệu chuẩn của dự án.
* [plan.md](plan.md): kế hoạch kiến trúc và triển khai kỹ thuật.
* [tasks.md](tasks.md): danh sách công việc (`T01` đến `T21`) và tiêu chí kiểm thử.
* [docs/architecture.md](docs/architecture.md): tài liệu kỹ thuật chi tiết và 12 lớp kiểm soát AI.
* [docs/data_sources.md](docs/data_sources.md): danh sách nguồn gốc, giấy phép và lịch sử duyệt dữ liệu.
* [docs/testing_workflow.md](docs/testing_workflow.md): quy trình viết kiểm thử theo từng đầu việc (TDD).
* [AGENTS.md](AGENTS.md): hướng dẫn cấu trúc, bất biến Harness, lệnh kiểm thử và ranh giới SDD cho Coding Agents.
* [constitution.md](constitution.md): nguyên tắc làm việc và phát triển dự án theo tài liệu đặc tả (SDD).
