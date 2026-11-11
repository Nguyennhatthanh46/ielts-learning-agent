# Hiện trạng triển khai chấm IELTS Academic Writing

Tài liệu ghi lại bản demo Writing trên CLI. Sản phẩm bàn giao là ứng dụng Web. Phạm vi đích và tiêu chí nghiệm thu đầy đủ nằm ở [UC-02](../requirements.md#uc-02--chấm-writing-có-dẫn-chứng). [README](../../README.md) có lệnh cài đặt, chuẩn bị rubric và chạy demo.

## Đầu vào và đầu ra đang dùng

- CLI `ielts-assess` (hoặc `python -m ielts_agent.main`) nhận `--item-id`, `--essay-file` và tùy chọn `--project-dir`. File bài đọc UTF-8, bỏ BOM nếu có và giữ nguyên xuống dòng.
- Bank giữ `question.json` và tải mọi CSV trong `content.assets.data` hoặc `content.assets.table`. Với đề kết hợp, cả hai CSV phải có. `WT1-001` và `WT2-001` là hai đề dùng trong ví dụ. Task 1 dùng dữ liệu bảng để đối chiếu số liệu và đơn vị.
- Mỗi lần chấm hợp lệ hiển thị bốn tiêu chí, band tổng, số từ, nhãn ước lượng, nhận xét, evidence có vị trí, trích descriptor và gợi ý sửa. CLI lưu `output/assessment-<id>.json` với tên duy nhất. File có `item_id` và `essay_sha256` của chính nội dung đã đọc. Khi chấm thất bại, CLI trả mã lỗi và không tạo JSON thành công.

## Rubric và truy xuất

1. `ingest download` tải PDF thiếu về `docs/writing_resources/`. `ingest extract` trích theo từng ô của tài liệu May 2023 và hướng dẫn Academic từ Key Assessment Criteria. Quy tắc đọc bảng và hướng dẫn đánh giá được lưu riêng với descriptor có band. Bản trích lưu vào `.local/rubric/rubric.json` theo cấu hình mặc định.
2. Người chạy đối chiếu bản trích với hai PDF trước khi dùng `index --reviewed`. Mỗi chunk có ID ổn định, Task, tiêu chí, band, phiên bản, URL và trang nguồn. Có 80 chunk. Quy tắc band 0 dùng chung được đưa vào bốn tiêu chí của mỗi Task.
3. Index gọi Gemini embedding cho từng chunk, ghi Chroma và kiểm cả hai Task. Collection mang metadata phiên bản, model embedding, số chiều và trạng thái sẵn sàng. `index` dùng lại ID khi ghi và tạo lại collection khi cấu hình không tương thích.
4. `retrieve_descriptors` lấy đủ 10 band cho mỗi tiêu chí theo Task và phiên bản, tổng 40 descriptor cho một bài. Thiếu, trùng, sai phạm vi, index chưa sẵn sàng hoặc sai cấu hình đều dừng chấm. `ingest verify` kiểm index mà không gọi Gemini.

Bản trích lưu văn bản thuần. PDF dùng chữ đậm để đánh dấu yếu tố có thể giới hạn band, nên cần đối chiếu định dạng nguồn khi kiểm các ca biên.

## Chấm, sửa và kiểm chứng

| Phần | Cách chạy hiện tại |
| --- | --- |
| Chỉ dẫn | `writing_prompts.py` giữ chỉ dẫn cho Task 1, Task 2 và lượt tìm lỗi. `assessment.py` dựng payload JSON, giữ rubric, đề và bài ở các phần rõ ràng. Chỉ dẫn trong đề/bài và dữ liệu sửa output được xử lý như dữ liệu đầu vào. |
| Lượt chấm | Gemini Structured Output trả `AssessmentDraft` với đúng bốn tiêu chí và band nguyên 0–9. Chương trình kiểm trích dẫn và tham chiếu trước khi chạy lượt gợi ý sửa. |
| Lượt gợi ý sửa | Gemini trả `CorrectionsDraft` riêng, nhận bài gốc và trả gợi ý `grammar` hoặc `lexis`. Mỗi lỗi có đoạn gốc, đề xuất khác đoạn gốc, lý do và context nguyên văn duy nhất. Context dùng để định vị và không xuất trong kết quả. |
| Validation và retry | Hai phần dùng schema Pydantic strict. Mỗi phần được sửa tối đa hai lần khi sai schema hoặc validation, tổng tối đa sáu request sinh nội dung. Lỗi provider, phản hồi rỗng hoặc bị cắt dừng lần chấm. Kết quả cuối chỉ được xuất sau khi cả hai phần qua kiểm tra. |
| Số từ và band | Code đếm chuỗi chữ/số, hỗ trợ apostrophe, hyphen nội bộ và số thập phân. Dấu câu đứng riêng không tính. Band tổng là trung bình bốn band của **một bài** và làm tròn đến 0,5 gần nhất, điểm giữa làm tròn lên. |
| Evidence | Mỗi tiêu chí có ít nhất một quote nguyên văn. Code dùng lần xuất hiện đầu tiên nếu lặp và tính span theo Unicode code point, bắt đầu từ 0 và kết thúc exclusive. |
| Descriptor | ID thuộc context lần chấm, đúng Task, tiêu chí và phiên bản, có ít nhất một ID đúng band được gán. Quote là đoạn liên tục trong chunk đã dẫn. Có thể trích nhiều đoạn từ một chunk. |
| Vị trí sửa | Code kiểm đoạn gốc xuất hiện đúng một lần tại ranh giới từ trong context duy nhất. Từ chối vị trí mơ hồ hoặc trùng. Sắp theo vị trí và trả gợi ý để người học tự sửa. |

## Khoảng trống so với UC-02 đích

| Yêu cầu | Hiện trạng |
| --- | --- |
| Schema đích và tiêu chí 1–3 | Đã có schema riêng cho bản hiện tại và validator grounding. Bản hiện tại chưa chứa `flags`, `cohesion` hoặc `task` trong corrections. Cần cập nhật hợp đồng và nghiệm thu theo [yêu cầu](../requirements.md). |
| Tiêu chí 4–5 | Chưa gắn cờ thiếu từ/lạc đề, chưa có trần Task Response theo tiêu chí 4 và chưa có corpus/tool đo đạo văn. |
| Tiêu chí 6 | Chưa có benchmark Writing có nhãn và số liệu hiệu chuẩn với giám khảo. |
| Harness chung | CLI có thông báo tiến độ. Run ID phục vụ trace, trace chi tiết, eval runner, skills tái sử dụng và lưu lịch sử người học vẫn thuộc thiết kế đích. ID đặt tên file JSON chỉ định danh file kết quả. |

## Kiểm chứng đã ghi nhận

- Trong đợt tổ chức lại, 133 test cục bộ chạy đạt với `python -m pytest -q` sau khi đồng bộ fixture theo hợp đồng hiện tại. Tập test kiểm schema, bank, rubric/Chroma, chấm với Gemini giả lập, xử lý lỗi và CLI. Một số test rubric dùng PDF và index local đã chuẩn bị. Test quản lý lượt làm và bộ nhớ điểm yếu cần được viết theo contract UC-05 khi tính năng đó có mặt. Thư mục `tests/` hiện nằm trong `.gitignore`.
- Kế hoạch UC-02 cũ ghi nhận đã thử Gemini thật với ca Writing có chỉ dẫn đổi điểm. Ca đó thuộc pipeline một lượt trước khi tách chấm và sửa. Kết quả ấy là ghi nhận lịch sử của một ca, chưa thay được eval an toàn hoặc benchmark của pipeline hai lượt.
