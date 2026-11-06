# nhom-45
SE373 Đồ án cuối kỳ — Nhóm 45: IELTS Learning Agent

Toàn bộ mã nguồn do AI tạo ra đều được các thành viên trong nhóm đọc và kiểm chứng.

Dự án hiện hỗ trợ ngân hàng đề IELTS Writing Academic, schema kết quả, trích xuất rubric, tạo embedding bằng Gemini và truy xuất descriptor từ Chroma. Chức năng chấm bài và kiểm chứng kết quả chưa được triển khai.

## Tiến độ
Đã triển khai bước 1–2 của kế hoạch UC02:
1. Tạo schema, dùng một đề mỗi Task trong bank hiện có làm ví dụ, cấu hình môi trường và dependency cần thiết.
2. Trích/duyệt rubric, tạo embedding, lưu Chroma và kiểm retrieval metadata cho cả hai Task.

## Cài đặt

Yêu cầu Python 3.11 trở lên. Trên Windows, chạy PowerShell tại thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
Copy-Item .env.example .env
```

Điền `GEMINI_API_KEY` trong `.env`. Các tùy chọn model, embedding, thư mục Chroma, rubric và ngân hàng đề có trong `.env.example`; biến môi trường của process được ưu tiên hơn `.env`.

Có thể dùng `requirements.lock.txt` để cài các phiên bản đã kiểm thử trên Windows.

## Chuẩn bị rubric

```powershell
# Chỉ tải khi chưa có hai PDF local.
.\.venv\Scripts\python.exe -m ielts_agent.ingest download
.\.venv\Scripts\python.exe -m ielts_agent.ingest extract
# Đối chiếu .local/rubric/rubric.json với hai PDF trước khi xác nhận.
.\.venv\Scripts\python.exe -m ielts_agent.ingest index --reviewed
.\.venv\Scripts\python.exe -m ielts_agent.ingest verify
```

Lệnh `index` sử dụng quota Gemini API. Khi đổi nguồn, model hoặc số chiều embedding, cần trích xuất, duyệt và tạo lại index. Rubric phiên bản May 2023 gồm 80 descriptor cho hai Task; truy xuất lấy đủ 10 band cho từng criterion.

Ngân hàng đề trong `data/bank` gồm 10 đề Task 1 và 10 đề Task 2. Ví dụ truy xuất rubric:

```python
from ielts_agent.bank import load_item
from ielts_agent.config import Settings
from ielts_agent.retrieval import retrieve_descriptors

settings = Settings.from_env()
item = load_item("WT1-001", settings.bank_dir)
context = retrieve_descriptors(item.test_part, settings)
```

## Kiểm tra

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=tmp\pytest
.\.venv\Scripts\python.exe -m pip check
```

Các kiểm thử cần PDF hoặc index sẽ được bỏ qua nếu chưa chuẩn bị dữ liệu.

## Tài liệu

- [Nguồn dữ liệu](docs/data_sources.md)
- [Kế hoạch triển khai UC02](docs/UC02_implementation_plan.md)

PDF, rubric đã trích, vector và khóa API được giữ local và không đưa vào Git.
