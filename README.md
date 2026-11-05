# nhom-45
SE373 Đồ án cuối kỳ — Nhóm 45: IELTS Learning Agent

Toàn bộ mã nguồn do AI tạo ra đều được các thành viên trong nhóm đọc và kiểm chứng.

Đã triển khai **bước 1–2 của kế hoạch UC02**: schema, tích hợp ngân hàng đề Academic hiện có,
cấu hình môi trường, trích rubric, embedding thật, Chroma local và retrieval
có lọc metadata. Các bước chấm bài, đếm từ, tính band, kiểm evidence với bài làm,
Structured Output và vòng sửa output sẽ triển khai sau.

## Cài đặt

Python 3.11 trở lên. Môi trường đã kiểm thực tế: Windows, Python 3.13,
Pydantic 2.14.2, Google GenAI 2.34.0, Chroma 1.5.9.

Chạy PowerShell tại thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
```

`pyproject.toml` khai báo dependency cần thiết. `requirements.lock.txt` ghi phiên bản
đã chạy thành công trên Windows; có thể cài bằng `pip install -r requirements.lock.txt`
trước khi cài package dự án với `pip install --no-deps --no-build-isolation -e .`.

Nếu setuptools báo `invalid variable` do đường dẫn thư mục tạm của Windows có
dấu ngoặc nhọn, đặt thư mục tạm trong workspace rồi chạy lại lệnh cài package:

```powershell
New-Item -ItemType Directory -Force tmp\build | Out-Null
$env:TEMP = "$PWD\tmp\build"
$env:TMP = "$PWD\tmp\build"
```

Nếu chưa có `.env`, sao chép `.env.example` thành `.env`, rồi điền
`GEMINI_API_KEY`. Biến môi trường của process được ưu tiên hơn `.env`.

| Biến | Mặc định | Vai trò |
|---|---|---|
| `GEMINI_API_KEY` | rỗng | Khóa gọi Gemini, không commit |
| `IELTS_MODEL_ID` | `gemini-3.1-flash-lite` | Dành cho bước chấm bài tiếp theo |
| `IELTS_EMBEDDING_MODEL` | `gemini-embedding-2` | Model tạo vector thật |
| `IELTS_EMBEDDING_DIMENSIONS` | `3072` | Số chiều embedding |
| `IELTS_VECTOR_DIR` | `.local/chroma` | Chroma persistent local |
| `IELTS_RUBRIC_DIR` | `.local/rubric` | Bản trích để duyệt |
| `IELTS_BANK_DIR` | `data/bank` | Thư mục chứa `writing_task_1/` và `writing_task_2/` |

## Trích, duyệt và xây index

```powershell
# Chỉ tải khi chưa có hai PDF local.
.\.venv\Scripts\python.exe -m ielts_agent.ingest download
.\.venv\Scripts\python.exe -m ielts_agent.ingest extract
# Đọc .local/rubric/rubric.json, đối chiếu từng ô với hai PDF trước khi xác nhận.
.\.venv\Scripts\python.exe -m ielts_agent.ingest index --reviewed
.\.venv\Scripts\python.exe -m ielts_agent.ingest verify
```

`index` gọi Gemini thật, có sử dụng quota API. Mỗi descriptor được gửi riêng vì
Embedding 2 gộp nhiều chuỗi đầu vào thành một vector. Đổi nguồn/model/số chiều
thì trích, duyệt và chạy lại index. ID ổn định và `upsert` tránh tạo bản trùng.
Index không hoàn chỉnh sẽ bị từ chối khi retrieval.

Bản descriptors được pin **May 2023**, metadata `version="2023-05"`.
Có **80 chunk**: hai Task × bốn criterion × band 0–9. Band 0 là ô dùng chung
được gắn cho mỗi criterion. Trích theo ô bảng, giữ câu chữ/phủ định, nối dòng
và giữ đoạn văn; loại đoạn mở đầu bằng `(General Training)` của Task Achievement.
Các điều kiện hạn chế band được giữ nguyên trong text của descriptor.
Quy tắc đọc bảng và key assessment criteria
được lưu riêng trong metadata collection, không gán band.

Retrieval dùng `collection.get(where=...)` với `test_part`, `criterion`, `version`,
lấy đủ 10 band cho mỗi criterion. Không dùng similarity để chọn band.
Kết quả có text, metadata, hướng dẫn và map `context.by_id` cho validator sau này.
Thiếu/trùng band, sai metadata hoặc lỗi store đều báo lỗi.

```python
from ielts_agent.config import Settings
from ielts_agent.bank import load_item
from ielts_agent.retrieval import retrieve_descriptors

settings = Settings.from_env()
item = load_item("WT1-001", settings.bank_dir)
context = retrieve_descriptors(item.test_part, settings)
assert len(context.by_id) == 40
```

## Đề mẫu và schema

Loader đọc trực tiếp định dạng ngân hàng hiện có, không chuyển đổi file đề:

```text
data/bank/writing_task_1/WT1-001/question.json
data/bank/writing_task_1/WT1-001/data.csv
data/bank/writing_task_2/WT2-001/question.json
```

Hỗ trợ cả 10 đề Task 1 (`WT1-001`–`WT1-010`) và 10 đề Task 2
(`WT2-001`–`WT2-010`). Hai đề dùng làm ví dụ là `WT1-001` về lượt sử dụng
xe đạp chia sẻ và `WT2-001` về dạy kỹ năng sửa đồ gia dụng ở trường.

Giữ nguyên `content.prompt`, `content.title`, `content.assets` và metadata của đề.
Code xác định `test_part` từ mã đề và thư mục tương ứng; `item.prompt_text` là
property đọc `content.prompt`. `item.task_data` chứa các bảng CSV đã nạp, theo
khóa asset `data` và/hoặc `table`, với header và giá trị chuỗi giữ nguyên từ CSV.
Đề kết hợp biểu đồ và bảng phải nạp cả hai file; ảnh chart là asset tùy chọn.
Không tự suy đoán đơn vị hoặc đổi định dạng số.

`AssessmentDraft` và `WritingAssessment` cùng dùng `extra="forbid", strict=True`.
Draft chỉ có quote trong evidence; kết quả cuối có vị trí, word count, overall
và disclaimer bắt buộc. Mỗi bản phải có đúng bốn criterion; band criterion là
số nguyên 0–9. `flags` bị từ chối theo phạm vi plan tối thiểu.
Schema chưa thay thế validator đối chiếu bài làm/context ở bước 3.

## Kiểm tra

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=tmp\pytest
.\.venv\Scripts\python.exe -m pip check
```

Kết quả ngày 04/11/2026: **62 passed**, không có dependency lỗi. Đã tạo 80 vector
thật, mỗi vector 3072 chiều và mở lại Chroma bằng process mới để kiểm cả hai Task.
Kiểm thử bao gồm lỗi schema, metadata, thiếu rubric, lọc version, nạp lại không
trùng và hồi quy lỗi lẫn chữ giữa các hàng band thấp ở PDF Task 2. Cả 20 đề hiện có
được kiểm nội dung, metadata và toàn bộ bảng CSV, gồm các đề dùng đồng thời hai bảng.
Kiểm thử Chroma dùng vector thật đã lưu, sao chép sang store tạm để thử lỗi.
Các kiểm thử cần PDF/index sẽ được skip nếu máy mới chưa chuẩn bị nguồn/index.

## Nguồn dữ liệu

Xem [nguồn và cách sử dụng](docs/data_sources.md). Hai PDF, bản trích và vector
được giữ local, đã thêm vào `.gitignore`. Khóa bí mật và thư mục tạm cũng được bỏ qua.
Chưa có dữ liệu người học thật hoặc benchmark trong phần triển khai này.

Tham chiếu API: [Gemini embeddings](https://ai.google.dev/gemini-api/docs/embeddings),
[Chroma metadata filtering](https://docs.trychroma.com/docs/querying-collections/metadata-filtering).

