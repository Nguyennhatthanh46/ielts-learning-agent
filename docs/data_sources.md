# Nguồn dữ liệu và cách sử dụng

Bảng dưới đây ghi các nguồn đang có trong repository hoặc được tải về lúc cài đặt. Nhu cầu dữ liệu của cả bảy UC nằm trong [yêu cầu hệ thống](requirements.md#dữ-liệu-và-nguồn).

| Dữ liệu | Nguồn | Phiên bản và sử dụng |
|---|---|---|
| Writing Band Descriptors | [IELTS Partners](https://ielts.org/cdn/ielts-guides/ielts-writing-band-descriptors.pdf) | Pin May 2023; chỉ lấy phần Academic và quy tắc dùng chung |
| Writing Key Assessment Criteria | [IELTS Partners](https://ielts.org/cdn/ielts-guides/ielts-writing-key-assessment-criteria.pdf) | Bản PDF local bốn trang; hướng dẫn đánh giá, không gán band |
| `WT1-001`–`WT1-010` | Bank có sẵn tại `data/bank/writing_task_1/` | Giữ nguyên metadata: `llm_generated_verified`, `CC0-1.0`, author `Project Team`, ngày 01/11/2026 |
| `WT2-001`–`WT2-010` | Bank có sẵn tại `data/bank/writing_task_2/` | Giữ nguyên metadata: `llm_generated_verified`, `CC0-1.0`, author `Project Team`, ngày 27/10/2026 |
| `RD-001`–`RD-006` | Bài Reading gốc do Gemini sinh cho dự án tại `data/bank/reading/` | `llm_generated_verified`, `CC0-1.0`, author `Project Team`. Tình huống giả lập, 692–788 từ, 8–10 câu. Model, ngày tạo, band mục tiêu, dạng câu và kết quả kiểm nằm trong từng file. |
| `LS-001`, `LS-002`, `LS-004`, `LS-005` | Script Listening gốc do Gemini sinh cho dự án tại `data/bank/listening/` | `llm_generated_verified`, `CC0-1.0`, author `Project Team`. Bốn bối cảnh giả lập, 415–549 từ, 9–10 câu. Audio được tạo từ các script này bằng Gemini TTS và lưu trong SQLite cục bộ. |

Các giá trị nguồn/giấy phép của đề ở bảng trên được đọc từ `question.json`,
không phải giấy phép hoặc chứng nhận kiểm duyệt do lượt triển khai này cấp thêm.
Ví dụ chạy dùng `WT1-001` và `WT2-001`; loader đọc được cả 20 đề theo cùng định dạng.
CSV được lấy từ `content.assets.data` và/hoặc `content.assets.table`; các đề kết hợp
dùng đủ cả hai file. Giữ nguyên nội dung đề, số liệu và metadata nguồn; tiêu đề cột CSV được bổ sung đơn vị theo biểu đồ.

Band descriptors và key criteria thuộc IELTS Partners: British Council, IDP IELTS
và Cambridge University Press & Assessment. Đây không phải dữ liệu CC0/CC BY.
[Thông báo bản quyền của IELTS](https://ielts.org/legal/ielts-copyright-and-trade-mark-statement)
quy định sử dụng cá nhân, phi thương mại, ghi công; việc tái xuất bản hoặc sử dụng
khác cần sự cho phép của chủ sở hữu. Không phân phối lại PDF, text đã trích hoặc
vector trong repository công khai. Script `python -m ielts_agent.ingest download`
tải bản nguồn chính thức về máy khi cần; các file đã có không bị ghi đè.

Bài viết trong [examples](../examples/) là dữ liệu giả lập để chạy CLI, chưa có điểm chuẩn. Các đề Reading/Listening dùng trang định dạng IELTS để tham khảo cấu trúc, với văn bản, câu hỏi và đáp án được sinh cho dự án. [IELTS Academic Reading](https://ielts.org/take-a-test/test-types/ielts-academic-test/ielts-academic-format-reading) · [IELTS Academic Listening](https://ielts.org/take-a-test/test-types/ielts-academic-test/ielts-academic-format-listening)

Chủ dự án sẽ cung cấp tập câu Reading/Listening có nhãn người kiểm cho UC-04. Nguồn Speaking, corpus kiểm đạo văn, ghi chú ngôn ngữ và các benchmark còn lại cần được bổ sung cùng thông tin quyền sử dụng trước khi dùng.
