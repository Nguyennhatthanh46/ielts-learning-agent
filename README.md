# IELTS Learning Agent

Đồ án cuối kỳ SE373, Nhóm 45.

Toàn bộ mã nguồn do AI tạo ra đều được các thành viên trong nhóm đọc và kiểm chứng.

Dự án xây dựng ứng dụng Web hỗ trợ tự luyện IELTS Academic cho bốn kỹ năng. Bản demo hiện tại chạy trên CLI và chấm Writing Task 1/2 bằng Gemini, dùng rubric truy xuất theo metadata từ Chroma và kiểm dẫn chứng trước khi xuất kết quả.

## Tài liệu dự án

| Tài liệu | Nội dung |
| --- | --- |
| [Đề bài gốc](docs/ielts_learning_agent.docx) | Yêu cầu đồ án. Bản DOCX lưu cục bộ. |
| [Quy trình phát triển 7 bước](docs/agent_guide/quy_trinh_phat_trien_phan_mem_7_buoc.md) | Cách quản lý yêu cầu, thiết kế và các vòng triển khai. |
| [Bước 1 · Phân tích yêu cầu](docs/requirements.md) | Phạm vi, bảy use case và tiêu chí chấp nhận. |
| [Bước 2 · Thiết kế tổng thể](docs/design/architecture.md) | Kiến trúc đích, trách nhiệm module, luồng dữ liệu và mã hiện có. |
| [Ghi chú triển khai Writing](docs/implementation/writing_assessment.md) | Hợp đồng đang chạy và phần UC-02 chưa đáp ứng. |
| [Nguồn dữ liệu](docs/data_sources.md) | Xuất xứ, phiên bản, giấy phép và vị trí dữ liệu. |

Tài liệu tham khảo về [Structured Output](docs/agent_guide/Structured_Output_and_Tool_Calling.md), [RAG](docs/agent_guide/RAG_Knowledge_Harness.md) và [Memory](docs/agent_guide/Memory_Context_Engineering_Prompt_Caching.md) nằm trong `docs/agent_guide/`.

## Cài đặt

Yêu cầu Python 3.11 trở lên. Trên Windows, chạy PowerShell tại thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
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

Ngân hàng đề trong `data/bank/` gồm 10 đề Task 1 và 10 đề Task 2.

## Chạy demo chấm Writing trên CLI

Sau khi chuẩn bị index, chạy từ thư mục dự án:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m ielts_agent.main --item-id WT1-001 --essay-file examples\task1.txt
.\.venv\Scripts\python.exe -X utf8 -m ielts_agent.main --item-id WT2-001 --essay-file examples\task2.txt
```

- Thay `--essay-file` bằng bài viết UTF-8 và chọn đúng `--item-id` trong `data/bank`. Các bài trong `examples/` chỉ là dữ liệu giả lập.
- Kết quả JSON được lưu với tên duy nhất trong `output/` thuộc thư mục dự án; thư mục được tạo tự động.
- JSON có `item_id` và `essay_sha256` để đối chiếu đề và phiên bản bài viết. Hash SHA-256 tính trên nội dung bài sau khi đọc UTF-8, bỏ BOM nếu có và giữ nguyên ký tự xuống dòng. Vị trí dẫn chứng tính theo Unicode code point trên cùng nội dung.
- Mỗi lần chấm sử dụng quota Gemini API. Điểm chỉ để luyện tập, chưa được hiệu chuẩn với giám khảo và không thay thế điểm IELTS chính thức.
- Chương trình gọi Gemini hai lần tuần tự: một lần chấm bốn tiêu chí, một lần tìm lỗi ngữ pháp và từ vựng. Mỗi phần có tối đa hai lượt sửa output riêng; nếu vẫn không hợp lệ thì không trả kết quả hoàn chỉnh.
- Với mỗi lỗi, model cung cấp cụm gốc và ngữ cảnh nguyên văn duy nhất. Code xác định vị trí trên bài gốc, từ chối ngữ cảnh mơ hồ và sắp xếp kết quả theo vị trí. Category chỉ gồm `grammar` và `lexis`.
