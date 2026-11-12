# Triển khai duyệt Writing trên Web M2

M2 thêm phiên đăng nhập, lịch sử Writing, hàng chờ giáo viên và báo cáo tuần vào Web M1. Cách cấu hình tài khoản và chạy FastAPI/Vite nằm trong [README](../../README.md#chạy-demo-chấm-writing-trên-web). Hợp đồng API và quy tắc xử lý nằm trong [thiết kế M2](../design/m2_writing_review.md).

- Web khởi tạo bốn tài khoản giả lập từ `.env` khi kho nghiệp vụ chưa có tài khoản. Mật khẩu lưu dưới dạng PBKDF2-SHA256 với salt riêng. Cookie phiên hết hạn sau tám giờ. Máy chủ lưu bản băm của token, giữ phiên qua lần khởi động lại và hủy token khi đăng xuất.
- Chạy một tiến trình FastAPI. `.local/m2.sqlite3` lưu bài gốc, kết quả, tài khoản và audit. `.local/m2_checkpoints.sqlite3` lưu vị trí LangGraph. Giữ cả hai file khi khởi động lại. Bản JSON chỉ tải được từ kết quả người học đã được phép đọc sau công bố.
- Web giữ tiến trình JSON Lines và trả mã lượt làm khi đã lưu điểm dừng. Worker chuyển sang `failed` nếu bị ngắt trước điểm dừng. Khi khởi động, máy chủ đối chiếu các lượt còn `scoring` với checkpoint. Lượt đã lưu bản chấm và điểm dừng xuất hiện trong hàng chờ.
- Báo cáo tính từ các lượt đã công bố, xếp theo tuần của ngày duyệt ở Việt Nam. Gemini được gọi khi chấm bài. Duyệt, công bố và xem báo cáo dùng SQLite.
- Khi giáo viên gửi lại yêu cầu duyệt cho lượt đã ghi quyết định và đang dừng trước bước tạo đề xuất của phiên bản cũ, workflow chuyển tiếp tới bước công bố. Kho SQLite đã tạo trước đây có thể giữ cột nhận xét cũ. API báo cáo chỉ đọc các trường cần cho số liệu và danh sách điểm.

## Kiểm thử

- Tại thư mục gốc, chạy `.\.venv\Scripts\python.exe -m pytest -q`. Test Web dùng phản hồi Gemini giả lập và hai file SQLite thật trong thư mục tạm. Các ca kiểm tra phạm vi lớp và chủ bài, khởi động lại, duyệt đồng thời, thử lại sau lỗi công bố, checkpoint cũ, ranh giới tuần và việc duyệt và đọc báo cáo khi thiếu khóa Gemini.
- Trong `frontend/`, chạy `npm.cmd test` và `npm.cmd run build`. Các test kiểm tiến trình UTF-8, kết thúc stream chờ duyệt, lỗi kết nối và vị trí bằng chứng Unicode.
- Demo ban đầu dùng bài `WT1-001` và tám lượt lịch sử giả lập trong SQLite riêng. Đã khởi động lại FastAPI khi bài đang chờ, kiểm hàng chờ của hai lớp, công bố bằng tài khoản giáo viên đúng lớp và đối chiếu bản JSON tải từ trình duyệt với SQLite. API trả `403` khi người học duyệt và `404` khi giáo viên lớp khác đọc hoặc duyệt bài. Duyệt lặp trả trạng thái đã công bố, audit có đúng một bản ghi duyệt và một bản ghi công bố. [Trace demo trước khi bỏ đề xuất tuần](m2_writing_review_trace.jsonl)
