# Thiết kế chi tiết M1 Writing trên Web

M1 đưa luồng Writing hiện có lên trình duyệt. Người học chọn đề Task 1 hoặc Task 2, nhập hoặc dán bài, theo dõi từng bước chấm rồi xem band, nhận xét, gợi ý sửa và dẫn chứng có nguồn. [Kế hoạch M1](../plan.md#m1--chấm-writing-trên-web) · [UC-02](../requirements.md#uc-02--chấm-writing-có-dẫn-chứng)

## Phạm vi và thành phần

Backend dùng **FastAPI** trong package Python hiện có. Frontend dùng **React, Vite và TypeScript** trong `frontend/`. Vite chuyển tiếp `/api` tới FastAPI khi chạy demo cục bộ. Giao diện M1 có một trang và một ô văn bản. Web vẽ biểu đồ Task 1 từ CSV và giữ bảng số liệu để đối chiếu theo thứ tự cột gốc. [Vite server.proxy](https://vite.dev/config/server-options.html#server-proxy)

FastAPI chịu trách nhiệm đọc bank, xác thực yêu cầu và gọi bộ chấm. React giữ bản văn đã gửi, hiển thị tiến trình và kết quả trong phiên trang. M1 đọc bank và Chroma hiện có. Tài khoản, lưu lượt làm, SQLite, checkpoint và duyệt điểm thuộc M2. Benchmark, đạo văn và các cờ còn thiếu thuộc M4.

## Hợp đồng HTTP

| Endpoint | Đầu vào | Kết quả |
| --- | --- | --- |
| `GET /api/writing/items` | Không có | JSON `{items: [{item_id, task_type, label}]}`. `task_type` là `task1` hoặc `task2`. Sắp theo mã đề. Label lấy từ tiêu đề nếu có, dùng chủ đề nếu thiếu. |
| `GET /api/writing/items/{item_id}` | Mã đề dạng `WT1-001` hoặc `WT2-001` | JSON `{item_id, task_type, question_type, title, prompt_text, task_data}`. Task 1 trả bảng `data` và/hoặc `table` dạng `{columns: string[], rows: string[][]}`. Web dùng `question_type` và `data` để vẽ biểu đồ. Task 2 trả `task_data: null`. |
| `POST /api/writing/assessments` | JSON `{item_id: string, essay_text: string}` | Luồng `application/jsonl` khi yêu cầu hợp lệ. Mỗi dòng là một sự kiện UTF-8. Lỗi trước khi mở luồng trả JSON theo bảng lỗi. |

Server kiểm kiểu dữ liệu và từ chối trường thừa. `item_id` phải đúng mẫu `^WT[12]-[0-9]{3}$` và tồn tại trong bank. `essay_text` cần có ít nhất một ký tự không phải khoảng trắng. Kiểm bài rỗng mà không cắt khoảng trắng của bản hợp lệ. Nội dung được chấm, băm và tính vị trí trên đúng chuỗi nhận từ JSON. Task lấy từ đề đã nạp.

Chủ dự án xác nhận giữ hợp đồng đầu vào này cho demo cục bộ, không đặt thêm giới hạn độ dài riêng trên Web. Chủ dự án cũng xác nhận căn cứ dùng rubric qua Gemini cho smoke test M1.4 với bài giả lập. Tài liệu nguồn và phạm vi sử dụng nằm trong [Nguồn dữ liệu](../data_sources.md).

### Sự kiện chấm

| `type` | Trường và ý nghĩa |
| --- | --- |
| `progress` | `stage: "retrieving_rubric"` khi lấy rubric. Các stage `generating`, `validating`, `repairing` có thêm `phase: "scoring" \| "corrections"` và `attempt: 1 \| 2 \| 3`. `repairing` đi trước lần gọi sửa thứ nhất hoặc thứ hai. |
| `result` | `assessment: WritingAssessment` theo schema hiện có và `rubric_sources: Record<string, RubricSource>` chỉ gồm các chunk được trích. `RubricSource` có `source_url: string` và `source_page: integer` tính từ 1. Đây là sự kiện kết thúc thành công. |
| `error` | `error: {code: string, message: string}`. Đây là sự kiện kết thúc thất bại. |

Luồng mở thành công dùng HTTP 200 và kết thúc bằng một `result` hoặc `error`. React đọc bằng `fetch`, giải mã UTF-8 và giữ phần dòng chưa hoàn chỉnh cho chunk mạng tiếp theo. Khi kết nối kết thúc trước sự kiện cuối, giao diện báo gián đoạn, giữ bài đã nhập và cho phép gửi lại thủ công. Nút chấm bị vô hiệu hóa trong lúc chờ. [FastAPI Stream Data](https://fastapi.tiangolo.com/advanced/stream-data/) · [MDN Fetch API](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch)

### Lỗi

| Trường hợp | Phản hồi |
| --- | --- |
| JSON hỏng, thân sai schema, bài trống hoặc mã đề sai định dạng | HTTP 400 cho JSON hỏng, 422 cho dữ liệu sai. Mã `invalid_request`. |
| Mã đúng mẫu nhưng đề không tồn tại | HTTP 404, `item_not_found`. |
| Bank lỗi, thiếu CSV khai báo hoặc thiếu cấu hình Gemini | HTTP 503 trước khi mở luồng, `bank_unavailable` hoặc `assessment_unavailable`. |
| Chroma thiếu, index chưa sẵn sàng hoặc rubric không hợp lệ | Sự kiện `error` với `rubric_unavailable`. Dừng trước lượt gọi Gemini. |
| Model lỗi, hết thời gian, trả kết quả không hoàn chỉnh hoặc hết lượt sửa | Sự kiện `error` với `assessment_failed`. Chỉ hiển thị thông báo ngắn để người dùng biết thao tác có thất bại. |
| Lỗi bất ngờ | HTTP 500 hoặc sự kiện `error` nếu đã mở luồng, mã `internal_error`. |

Các phản hồi JSON lỗi dùng cùng dạng `{error: {code, message}}`. Backend giữ khóa Gemini phía máy chủ và dùng thông báo tiếng Anh cố định cho từng mã lỗi. Nội dung bài, phản hồi thô của model và chi tiết ngoại lệ không được đưa vào log Web hoặc thông báo người dùng. Web không tự gửi lại bài. Bộ chấm giữ chính sách hiện tại với tối đa hai lượt sửa cho mỗi phần và timeout mỗi request Gemini theo cấu hình SDK đang dùng.

## Tích hợp bộ chấm và nguồn rubric

```mermaid
sequenceDiagram
    participant R as React
    participant W as FastAPI
    participant A as Bộ chấm Writing
    participant S as Chroma và Gemini
    R->>W: POST mã đề và bài viết
    W->>W: Kiểm yêu cầu và nạp đề
    W->>A: Chạy chấm trong worker
    A->>S: Truy xuất rubric theo Task
    A-->>W: Đang truy xuất rubric
    W-->>R: progress
    A->>S: Chấm và tìm gợi ý sửa
    A-->>W: Tiến trình sinh và kiểm từng phần
    W-->>R: progress
    A-->>W: Kết quả đã kiểm và nguồn đã dùng
    W-->>R: result hoặc error
```

Tách phần chạy chấm sau khi nạp đề thành hàm dùng chung cho CLI và Web. Hàm nhận `WritingItem`, `Submission`, `Settings` và callback tiến trình có kiểu. CLI giữ cách gọi `assess_writing(item_id, essay_text, settings, progress)`, ánh xạ callback về thông báo hiện có và nhận lại `WritingAssessment` để xuất JSON như trước. Web chạy phần đồng bộ trong worker và chuyển sự kiện sang luồng HTTP theo thứ tự phát sinh. Khi trình duyệt đóng kết nối, ngừng gửi sự kiện và dừng trước lượt gọi model kế tiếp nếu lượt đang chạy chưa thể hủy.

Tạo map nguồn từ chính `DescriptorContext` dùng trong lần chấm. Sau khi validator xác nhận các trích dẫn, lấy `source_url` và `source_page` theo từng `chunk_id` trong kết quả. Kiểm đủ metadata trước khi trả kết quả và dựng liên kết PDF dạng `<source_url>#page=<source_page>`. Dùng metadata Chroma do pipeline nạp rubric tạo, với URL PDF đã cấu hình trong ứng dụng. Cách này giữ liên hệ với lần truy xuất đã kiểm, kể cả khi index được nạp lại sau đó.

## Hiển thị dẫn chứng

Kết quả hiển thị nhãn điểm ước lượng, tổng band, số từ và bốn tiêu chí. Mỗi tiêu chí có band, nhận xét, trích đoạn bài và trích đoạn rubric kèm nguồn. Khi chọn một dẫn chứng, giao diện đánh dấu đúng đoạn trong bản bài đã gửi. React dùng vị trí tính theo Unicode code point của Python, trong khi chỉ số chuỗi JavaScript tính theo đơn vị UTF-16. [MDN String iterator](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/String/Symbol.iterator)

```text
points = Array.from(bản bài đã gửi)
kiểm 0 <= start_char < end_char <= points.length
đoạn = points.slice(start_char, end_char).join("")
nếu đoạn khớp quote, hiển thị phần trước + đoạn đánh dấu + phần sau
nếu không khớp, chỉ hiển thị quote và thông báo vị trí không khớp
```

Render bài, trích dẫn và nhận xét dưới dạng văn bản. Giữ xuống dòng bằng CSS. Mỗi lần nộp lấy một bản văn riêng để kết quả và vị trí luôn đi cùng bài đã chấm.

## Kiểm thử và bàn giao M1

| Ca | Cách kiểm và kết quả cần đạt |
| --- | --- |
| Task 1 và Task 2 | Chấm `WT1-001` và `WT2-001` từ Web. Có bốn tiêu chí đúng Task, nhãn ước lượng, gợi ý sửa và PDF đúng trang. Kiểm thêm đề Task 1 kết hợp để thấy đủ hai bảng. |
| Tiến trình và lượt sửa | Giả lập một draft sai rồi draft hợp lệ. Trình duyệt hiện tiến trình chấm, kiểm, sửa và gợi ý sửa đúng thứ tự. Chỉ hiện kết quả sau khi cả hai phần hợp lệ. |
| Unicode và luồng dữ liệu | Thử tiếng Việt, emoji trước đoạn trích và văn bản có xuống dòng. Chia một dòng JSON và một ký tự UTF-8 qua nhiều chunk mạng để kiểm parser. Trích dẫn vẫn được đánh dấu đúng. |
| Đầu vào và phụ thuộc lỗi | Thử bài trống, mã đề sai, bank lỗi, thiếu rubric và model lỗi. Kiểm HTTP hoặc sự kiện theo contract, không có kết quả thành công. |
| Mất kết nối | Ngắt luồng trước sự kiện cuối. Giao diện báo gián đoạn, giữ bài và chỉ gửi lại khi người dùng thao tác. |
| Hồi quy CLI | Chạy lại test cục bộ cho CLI, schema và rubric. Kiểm CLI vẫn xuất JSON theo schema hiện có. |

Đưa test Web mới vào Git. Test API đặt ở `web_tests/`, dùng phản hồi giả lập và fixture nhỏ để chạy được từ checkout sạch. Giữ bộ test cục bộ ở `tests/` theo cách quản lý hiện tại. Với tiến trình, chạy thêm một ca trình duyệt trên máy chủ thật để thấy sự kiện xuất hiện trước khi có kết quả. Chạy smoke test Gemini thật cho cả hai Task bằng bài giả lập sau khi chuẩn bị rubric. [FastAPI Testing Events](https://fastapi.tiangolo.com/advanced/testing-events/)

Điểm vào là `ielts_agent.web:app`. [README](../../README.md#chạy-demo-chấm-writing-trên-web) ghi cách cài đặt, chạy FastAPI, Vite và kiểm thử. [Ghi chú triển khai M1](../implementation/m1_writing_web.md) ghi kết quả kiểm chứng.

M1.2 triển khai API, M1.3 triển khai trang React, M1.4 kiểm hai Task, tiến trình và hồi quy CLI. Bộ hồi quy cục bộ trước M1 hiện đạt 133 test.
