# IELTS Learning Agent

Đồ án cuối kỳ SE373, Nhóm 45.

Toàn bộ mã nguồn do AI tạo ra đều được các thành viên trong nhóm đọc và kiểm chứng.

Dự án xây dựng ứng dụng Web hỗ trợ tự luyện IELTS Academic cho bốn kỹ năng. Bản M1 chấm Writing Task 1/2 trên trình duyệt bằng Gemini, truy xuất rubric từ Chroma và kiểm dẫn chứng trước khi trả kết quả. CLI phục vụ demo và kiểm thử hồi quy.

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

## Chạy demo chấm Writing trên Web

Sau khi chuẩn bị rubric, chạy FastAPI từ thư mục gốc:

```powershell
.\.venv\Scripts\python.exe -m uvicorn ielts_agent.web:app --host 127.0.0.1 --port 8000
```

Mở PowerShell thứ hai tại thư mục gốc. Dùng Node.js 22.12+ trong dòng 22 hoặc Node.js 24+.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Mở địa chỉ localhost Vite in ra. Chọn `WT1-001` và dán bài trong `examples/task1.txt`, sau đó thử `WT2-001` với `examples/task2.txt`. Bấm dẫn chứng để đánh dấu đoạn trong bài đã nộp. Liên kết cạnh mỗi trích đoạn mở PDF nguồn tại số trang hiển thị.

Demo M1 chạy trên máy cục bộ, dùng bài giả lập. Mỗi lần chấm qua Web gọi Gemini bằng khóa phía máy chủ.

Từ thư mục gốc, chạy `.\.venv\Scripts\python.exe -m pytest -q web_tests` để kiểm API với model giả lập. Trong `frontend/`, chạy `npm.cmd test` và `npm.cmd run build`.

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
