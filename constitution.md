# CONSTITUTION — IELTS LEARNING AGENT

## Nguyên tắc cốt lõi
- Luôn tuân thủ 100% các quy tắc trong file này.
- Phạm vi dự án là đồ án môn học, không phải sản phẩm cho production, nên đừng làm hệ thống phức tạp quá.
- Khi gặp bất kỳ thông tin, yêu cầu hoặc vấn đề nào còn mơ hồ, thiếu rõ ràng hoặc có nhiều cách hiểu, hãy chủ động dừng lại và đặt câu hỏi để xác nhận với tôi. Không tự suy diễn rồi triển khai khi chưa làm rõ. Chỉ tiếp tục sau khi đã thống nhất.
- Đã làm việc gì thì phải làm cho cẩn thận, có trách nhiệm, tránh làm qua loa cho xong việc.
- Ưu tiên thực hiện P1 trong spec.md trước, chưa làm P2 P3.
- Khi viết `tests` và code, bắt buộc tuân thủ quy trình trong `docs/testing_workflow.md`; code viết ra phải chạy qua `tests` và đạt 100% thì mới chấp nhận.
- Luôn viết Prompt cho Agent bằng tiếng Anh.
- Luôn comment code bằng tiếng Anh.
- Khi viết file tài liệu, dùng ngôn ngữ có súc tích, chính xác, mang tính kỹ thuật, tránh lan man hoặc mơ hồ.
- Ngôn ngữ mặc định của giao diện người dùng là tiếng Việt. Tuy nhiên, đối với các thuật ngữ, nội dung hoặc thành phần liên quan đến việc học tiếng Anh mà bản dịch tiếng Việt không tự nhiên hoặc làm mất đi ý nghĩa ban đầu, hãy ưu tiên giữ nguyên tiếng Anh.
- Giả định là ngân hàng đề, bộ dữ liệu chấm có đáp án, ghi chú ngữ pháp và từ vựng về lỗi thường gặp của người Việt với cấu trúc lưu trữ mà hệ thống mong muốn đã được cung cấp rồi (mặc dù có thể chưa xuất hiện).

## Quy trình phát triển hệ thống Spec-driven development (SDD)
1. Viết `spec.md`: Xác định hệ thống cần (NEED) những chức năng và hành vi nào.
2. Clarify: Rà soát các điểm còn mơ hồ trong `spec.md`, hỏi để làm rõ và cập nhật lại `spec.md` khi đã thống nhất.
3. Viết `plan.md`: Thiết kế kiến trúc và cách triển khai (HOW) cho các chức năng trong `spec.md`.
4. Chia `tasks`: Tách `plan.md` thành các task nhỏ, độc lập, có tiêu chí hoàn thành rõ ràng để dễ làm và dễ review code.
5. Viết `tests` theo từng task (`Per-Task TDD`): Với mỗi task trong `tasks.md`, bắt buộc tuân thủ phân loại và quy trình trong `docs/testing_workflow.md`.
6. Thực thi & kiểm chứng từng task: Viết code tối giản đúng 100% `spec.md` để pass `tests` của task hiện tại.
7. Chạy hồi quy & cập nhật tiến trình: Chạy lại toàn bộ `tests` offline hiện có; chỉ đánh dấu `[x]` vào `tasks.md`, ghi chú ngắn gọn kết quả kiểm thử và chuyển sang task kế tiếp khi đạt 100%.

Lưu ý: trong quá trình phát triển hệ thống, nếu thấy có điểm nào chưa hợp lý ở bất cứ file quy trình nào (spec.md, plan.md, tasks.md) thì hãy hỏi ngay, vì chưa chắc cách giải quyết trong các file đó đã đúng 100%.

`spec.md` là nguồn sự thật (khi đổi yêu cầu, sửa `spec.md` trước rồi cập nhật lần lượt `plan.md`, `tasks.md`, `tests`, `code`; việc cập nhật tiến trình không làm thay đổi `spec.md`).    