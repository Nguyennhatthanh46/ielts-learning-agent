# nhom-45
SE373 Đồ án cuối kỳ — Nhóm 45: IELTS Learning Agent

Toàn bộ mã nguồn do AI tạo ra đều được các thành viên trong nhóm đọc và kiểm chứng.

Dự án chấm IELTS Academic Writing Task 1/Task 2 bằng Gemini, dùng rubric truy xuất từ Chroma theo metadata. Kết quả qua Structured Output, Pydantic và kiểm chứng evidence/descriptor refs trước khi hiển thị hoặc xuất JSON.

## Tiến độ
Đã hoàn thành các bước triển khai 1–5 của kế hoạch UC02.
Chưa làm plagiarism, `flags`, benchmark Writing, trace hoặc giao diện nâng cao. Điểm chỉ là ước lượng để luyện tập, chưa được hiệu chuẩn với giám khảo.

## Cài đặt

Yêu cầu Python 3.11 trở lên. Trên Windows, chạy PowerShell tại thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
Copy-Item .env.example .env
```

Điền `GEMINI_API_KEY` trong `.env`.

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

## Chấm bài

Sau khi chuẩn bị index, chạy từ thư mục dự án:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m ielts_agent.main --item-id WT1-001 --essay-file examples\task1.txt
.\.venv\Scripts\python.exe -X utf8 -m ielts_agent.main --item-id WT2-001 --essay-file examples\task2.txt
```

- Thay `--essay-file` bằng bài viết UTF-8 và chọn đúng `--item-id` trong `data/bank`. Các bài trong `examples/` chỉ là dữ liệu giả lập.
- Kết quả JSON được lưu với tên duy nhất trong `output/` thuộc thư mục dự án; thư mục được tạo tự động.
- JSON có `item_id` và `essay_sha256` để đối chiếu đề và phiên bản bài viết. Hash SHA-256 được tính trên nội dung bài sau khi đọc UTF-8, bỏ BOM nếu có và giữ nguyên ký tự xuống dòng; offsets tính theo Unicode code point trên cùng nội dung đó.
- Mỗi lần chấm sử dụng quota Gemini API. Điểm chỉ để luyện tập, chưa được hiệu chuẩn với giám khảo và không thay thế điểm IELTS chính thức.
- Chương trình gọi Gemini hai lần tuần tự: một lần chấm bốn tiêu chí, một lần tìm lỗi ngữ pháp và từ vựng. Mỗi phần có tối đa hai lượt sửa output riêng; nếu vẫn không hợp lệ thì không trả kết quả hoàn chỉnh.
- Với mỗi lỗi, model cung cấp cụm gốc và ngữ cảnh nguyên văn duy nhất. Code xác định vị trí trên bài gốc, từ chối ngữ cảnh mơ hồ và sắp xếp kết quả theo vị trí. Category chỉ gồm `grammar` và `lexis`.


## Tài liệu

- [Nguồn dữ liệu](docs/data_sources.md)
- [Kế hoạch triển khai UC02](docs/UC02_implementation_plan.md)
