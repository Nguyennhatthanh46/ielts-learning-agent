# Triển khai Reading và Listening trên Web M3

Người học đăng nhập theo hướng dẫn Web, chọn **Practice**, rồi mở đề đã kiểm chứng trong bank hoặc chọn kỹ năng, chủ đề và band mục tiêu để sinh đề mới. Khi làm Listening, Web hiển thị trình phát audio và câu hỏi. **Review and submit** mở bước xác nhận. Sau **Confirm submission**, Web hiện điểm, đáp án và dẫn chứng. Transcript Listening xuất hiện ở bước này để người học đối chiếu. Đường dẫn của lượt làm có thể mở lại bằng tài khoản đã tạo lượt. [Hướng dẫn Web](../../README.md#chạy-demo-chấm-writing-trên-web)

## Cấu hình và dữ liệu

- `IELTS_PRACTICE_MODEL_ID` mặc định là `gemini-3.8-flash`. Bước sinh của model này dùng suy luận thấp. Solver gọi độc lập, dùng mức mặc định của model. `IELTS_MODEL_ID` cấu hình Writing.
- FastAPI nạp seed từ `data/bank/reading/*.json` và `data/bank/listening/*.json` vào SQLite nghiệp vụ `.local/m2.sqlite3`. Khi khởi động lại, ID seed giống và dữ liệu giống được bỏ qua. Xung đột ID hoặc văn bản trùng báo lỗi khởi tạo Practice.
- `IELTS_PRACTICE_TTS_MODEL_ID` mặc định là `gemini-3.8-flash-lite-tts`. Đề Listening mới có audio khi xuất hiện trong bank. Khi mở đề cũ hợp lệ lần đầu, Web tạo WAV và lưu vào SQLite để dùng cho các lượt làm sau. Nếu bước này thất bại, có thể bấm **Retry audio**.
- Đề `LS-005` có hai người nói và thay cho `LS-003`. Những đề có hơn hai nhãn người nói trong cơ sở dữ liệu cũ bị rút khỏi bank. Kết quả các lượt đã nộp vẫn đọc được.
- Kết quả kiểm từng câu được lưu cùng mục bank. Trace của quá trình sinh nằm trong `.local/practice_trace.jsonl` và ghi model, phiên bản prompt, kết quả từng lớp, thời gian và token. Nội dung đề và đáp án nằm trong bank.
- Đề sinh dùng prompt `practice-3` với giới hạn hai người nói cho Listening, hướng dẫn số đoạn, độ dài từng đoạn và thông tin về lỗi ở lượt trước. Validator dùng số từ đếm bằng code để quyết định phát đề.
- Hai seed `RD-001` và `RD-002` đã qua hai lớp kiểm với Gemini 3.1 Flash-Lite. Tám seed còn lại dùng Gemini 3.8 Flash. Sau khi `RD-003` trượt ba lượt vì văn bản quá ngắn với Flash-Lite, chủ dự án chốt model riêng cho M3. Khi thấy một lượt sinh với 3.8 Flash mất gần 65 giây và gần chạm trần đầu ra, chủ dự án chốt thử mức suy luận thấp cho bước sinh.

## Kiểm thử

Tại thư mục gốc, chạy `.\.venv\Scripts\python.exe -m pytest web_tests/test_practice_api.py -q`. Tại `frontend/`, chạy `npm.cmd test` và `npm.cmd run build`.

Đã chạy bộ hồi quy đầy đủ với 166 test Python, 4 test frontend và build TypeScript/Vite thành công. FastAPI TestClient và demo dùng loopback. Trong sandbox Windows của lần chạy này, cần chạy các lệnh dùng loopback ngoài sandbox.

Sau khi bổ sung audio, smoke test Gemini thật tạo WAV cho hội thoại `LS-001`, độc thoại `LS-004` và đề thay thế `LS-005`. Cả ba lượt chỉ trả transcript sau nộp và dùng lại WAV khi yêu cầu audio lần tiếp theo. Trên trình duyệt, phát audio của `LS-005`, xác nhận nộp và kiểm tô sáng dẫn chứng trong transcript.

## Demo tích hợp M3.4

1. Đăng nhập người học lớp A. Nộp [bài Writing giả lập](../../examples/task1.txt) cho `WT1-001`. Kiểm tra bài chờ duyệt, chưa có điểm trong màn hình lượt làm và báo cáo tuần.
2. Dừng và khởi động lại FastAPI, giữ cả file SQLite nghiệp vụ và checkpoint. Mở lại lượt đã nộp. Giáo viên lớp B có hàng duyệt trống. Giáo viên lớp A mở đúng lượt và duyệt. Người học thấy một lượt đã công bố trong báo cáo tuần với nhãn **Teacher reviewed**.
3. Mở trích dẫn rubric. Lần chạy mẫu mở PDF trang 3 trong trình duyệt và đối chiếu tám trích đoạn của bốn tiêu chí với các ô Task 1 ở trang 3–4. Gọi lặp API duyệt và đối chiếu SQLite, chỉ có một sự kiện duyệt và một sự kiện công bố.
4. Mở **Practice**. Chọn `RD-003`, làm bài, xác nhận nộp, chọn dẫn chứng để tô sáng và tải lại trang kết quả. Sau đó sinh Listening chủ đề Environment, band mục tiêu 6.0, và nộp câu Completion hai từ. Kết quả mẫu lần lượt là 2/10 và 3/10. Gọi lại API với cùng đáp án nhận kết quả cũ. Đổi đáp án nhận 409. Người học lớp B đọc và nộp lượt của lớp A nhận 404.

Lần sinh Listening qua Web dùng 2 lượt model, 4.363 token và 20,8 giây tổng thời gian gọi model. Ước tính khoảng 0,0106 USD theo đơn giá Standard Paid tại thời điểm chạy. [Trace demo giả lập](m3_reading_listening_trace.jsonl) · [Đơn giá Gemini Developer API](https://ai.google.dev/gemini-api/docs/pricing)

## Eval UC-04

Chủ dự án sẽ cung cấp bộ ít nhất 40 câu có nhãn người kiểm, gồm câu đúng và câu cài khóa sai. Dữ liệu nằm ngoài bank. Runner nhận JSON UTF-8 theo cấu trúc dưới đây.

- `version`, `reviewed_by` và danh sách `exercises`.
- Mỗi exercise có `skill`, nguyên văn `text` và `cases` theo thứ tự đề.
- Mỗi case có `question` (ID, dạng, prompt, options, max_words, đáp án ứng viên và quote), `expected_answer` do người kiểm xác nhận và `rationale` ghi căn cứ. Dạng câu và giá trị đáp án theo [hợp đồng M3](../design/m3_reading_listening.md#hợp-đồng-bài-và-đáp-án). Khóa đúng và căn cứ người kiểm giữ ở phía runner.

```powershell
.\.venv\Scripts\python.exe -m evals.practice .local/m3_eval_reviewed.json --output .local/m3_eval_report.json
```

Runner ghi số câu sai bị bắt, số câu đúng bị loại, mẫu số, model, phiên bản prompt và kết quả từng lớp. Exit code 0 khi đạt cả hai ngưỡng, 1 khi trượt và 2 khi dữ liệu hoặc lần chạy lỗi. Runner đã qua kiểm thử với phản hồi giả lập. Hai tỷ lệ nghiệm thu đang chờ bộ nhãn người kiểm.
