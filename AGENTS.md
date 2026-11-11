# Hướng dẫn phát triển IELTS Learning Agent

- Dùng [quy trình phát triển 7 bước](docs/agent_guide/quy_trinh_phat_trien_phan_mem_7_buoc.md). Bắt đầu từ [đề bài gốc](docs/ielts_learning_agent.docx), [yêu cầu](docs/requirements.md) và [thiết kế tổng thể](docs/design/architecture.md).
- Sản phẩm bàn giao là ứng dụng Web cho người học và giáo viên. CLI phục vụ demo và kiểm tra luồng chấm Writing hiện có.
- Khi yêu cầu, phạm vi hoặc quyết định thiết kế còn mơ hồ, hỏi người phụ trách dự án trước khi chốt. Ghi các điểm chờ xác nhận cùng căn cứ trong tài liệu liên quan.
- Ghi mục tiêu và tiêu chí chấp nhận trong Requirements, quyết định và giao diện trong Design Docs, cách chạy và khác biệt thực tế trong Implementation Notes. Lặp thiết kế chi tiết, triển khai và kiểm thử theo milestone.
- Dùng tiếng Anh trong mã nguồn, prompt, docstring và thông báo ứng dụng. Tài liệu dự án có thể dùng tiếng Việt. Giữ nguyên văn bài làm và đoạn trích nguồn để đối chiếu vị trí.
- Dùng dữ liệu giả lập cho test và trace mẫu. Giữ secret và dữ liệu người học thật ngoài Git. Kiểm nguồn và giấy phép khi bổ sung đề, rubric hoặc benchmark.
