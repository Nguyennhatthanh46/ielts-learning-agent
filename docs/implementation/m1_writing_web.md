# Triển khai chấm Writing trên Web M1

M1 đưa bộ chấm Writing hiện có lên Web cục bộ. Chạy FastAPI và Vite theo [README](../../README.md#chạy-demo-chấm-writing-trên-web). API và giao diện theo [thiết kế M1](../design/m1_writing_web.md).

- FastAPI nạp đề và các CSV khai báo, kiểm yêu cầu, rồi gửi tiến trình và kết quả theo JSON Lines. Worker dừng ở callback kế tiếp khi kết nối ngắt. Lượt gọi Gemini đang chạy có thể tiếp tục đến khi trả về hoặc hết timeout.
- Web và CLI gọi chung lõi chấm hai phần. Web lấy URL và trang PDF từ context Chroma đã dùng để kiểm trích dẫn. CLI tiếp tục xuất `WritingAssessment` vào `output/`.
- Writing Task 1 vẽ biểu đồ đường, cột hoặc tròn trên Web từ CSV của đề. Người học có thể mở **View chart data** để xem số liệu gốc. Bảng riêng của đề kết hợp hiển thị bên dưới biểu đồ.
- React giữ bản văn nộp trong phiên trang và dùng vị trí theo Unicode code point để đánh dấu đúng dẫn chứng. Trình duyệt gửi bài lại khi người học bấm chấm. Tài khoản, lịch sử và duyệt điểm thuộc M2.

## Kiểm chứng

| Ca | Cách chạy và kết quả |
| --- | --- |
| API với model giả lập và hồi quy CLI | `python -m pytest -q web_tests tests` đạt 147 test, gồm 14 test Web và 133 test hồi quy cục bộ. Checkout sạch có thể chạy `python -m pytest -q web_tests` với bank trong repo. |
| Kiểm phía trình duyệt và build | Chạy `npm.cmd test` và `npm.cmd run build` trong `frontend/`. Bốn test qua, gồm UTF-8 chia chunk, luồng gián đoạn, lỗi cuối và vị trí có emoji với CRLF. |
| Demo trình duyệt với model giả lập | Cả hai Task hiện bốn tiêu chí, dẫn chứng và liên kết trang PDF. Đã thấy tiến trình chấm và sửa trước kết quả, hai bảng ở `WT1-009`, và bài được giữ sau lỗi model. |
| Index thực | Chạy `python -m ielts_agent.ingest verify`. Cả hai Task trả đủ 40 descriptor. |
| Smoke test Gemini thật qua API | Dùng `examples/task1.txt` và `examples/task2.txt` với hai mã đề tương ứng. `WT1-001` trả kết quả trong 6,3 giây với 2 lượt gọi, dẫn trang 3–4. `WT2-001` trả kết quả trong 13,2 giây với 4 lượt gọi, dẫn trang 8–9. Cả hai qua kiểm vị trí dẫn chứng và đối chiếu trích đoạn, Task, URL và trang với rubric cục bộ. |

Để tái lập smoke test, dùng hai bài trong README, kiểm bốn tiêu chí và nhãn ước lượng, chọn một dẫn chứng để đối chiếu đoạn được đánh dấu, rồi mở các liên kết PDF và kiểm đoạn trích trên trang được ghi. Số lượt gọi, thời gian và trang được chọn phụ thuộc phản hồi Gemini. Đo chất lượng chấm trên benchmark thuộc M4.
