# Thiết kế tổng thể IELTS Learning Agent

Thiết kế hướng tới ứng dụng Web cho UC-01 đến UC-07 trong [yêu cầu hệ thống](../requirements.md). Trình duyệt giao tiếp với tầng Web phía máy chủ, nơi các luồng nghiệp vụ Python dùng SQLite cục bộ và LangGraph cho workflow có trạng thái.

## Kiến trúc đích

```mermaid
flowchart LR
    Learner["Người học"] --> Web["Giao diện Web trên trình duyệt"]
    Teacher["Giáo viên"] --> Web
    Web --> Server["Tầng Web phía máy chủ"]
    Server --> Access["Phiên, vai trò và phạm vi truy cập"]
    Access --> Flow["Dịch vụ use case và điều phối workflow"]
    Flow --> Model["Cổng gọi LLM"]
    Model --> Provider["LLM API"]
    Flow --> Tools["Công cụ và skill theo phạm vi"]
    Flow --> Verify["Kiểm schema, nghiệp vụ và bằng chứng"]
    Tools --> Bank["Ngân hàng đề"]
    Tools --> RAG["Truy xuất rubric"]
    Tools --> Store["Kho nghiệp vụ và checkpoint"]
    RAG --> Chroma["Chroma cục bộ"]
    Store --> SQLite["SQLite cục bộ"]
    Flow --> Trace["Trace và audit"]
    Eval["Eval runner"] --> Flow
    Eval --> Bench["Bộ dữ liệu chuẩn và ca an toàn"]
```

| Thành phần | Trách nhiệm và giao diện ở mức tổng quan | Use case |
| --- | --- | --- |
| Giao diện Web | Nhận bài làm, xác nhận và quyết định duyệt từ trình duyệt. Hiển thị tiến trình, kết quả, vị trí dẫn chứng và nguồn điểm theo vai trò. | Tất cả |
| Tầng Web và kiểm soát truy cập | Nhận yêu cầu từ trình duyệt, xác thực phiên và kiểm quyền theo người học hoặc lớp trước khi gọi dịch vụ nghiệp vụ. Trả về dữ liệu trong phạm vi được phép. | Tất cả |
| Điều phối use case | Nhận yêu cầu kèm scope, gọi công cụ và validator, trả kết quả hoặc trạng thái chờ. Workflow có trạng thái được lưu để tiếp tục qua phiên, ví dụ Speaking, cập nhật kế hoạch và duyệt điểm. | Tất cả |
| Bank và chấm theo đáp án | Lấy đề đúng kỹ năng/độ khó. Tách quyền đọc đề khỏi quyền đọc đáp án, chỉ cấp đáp án sau nộp. Quản lý nguồn và quyền dùng của đề mới. | UC-01/02/03/04 |
| Kho tri thức và công cụ đọc | Chuẩn bị nguồn được phép, truy xuất rubric theo kỹ năng/Task, tiêu chí và phiên bản. Trả ID chunk và văn bản cho workflow. Corpus kiểm đạo văn và ghi chú học tập có mục đích truy cập riêng. | UC-02/03/06 |
| Model, skill và kiểm chứng | Dựng context và schema theo nhiệm vụ. Dùng code cho điểm tính được, span, ràng buộc và quyền. Với chấm hội đồng hoặc solver, dựng context riêng theo vai trò. | UC-01/02/03/04/06 |
| Kho nghiệp vụ và checkpoint | Lưu tài khoản, lớp, lượt làm, điểm và trạng thái duyệt, bộ nhớ, thẻ SRS, kế hoạch, báo cáo và vị trí workflow. Dịch vụ nghiệp vụ truy cập qua scope, bao gồm thao tác xóa theo người học. | UC-01/03/05/06/07 và lịch sử UC-02 |
| Báo cáo và duyệt | Tạo số liệu từ dữ liệu được phép, đối chiếu với kho nghiệp vụ, khóa phát hành điểm cần duyệt đến khi có quyết định hợp lệ. | UC-07 |
| Trace, audit và eval | Trace vận hành theo run ID, audit theo người thao tác và quyền. Eval gọi luồng nghiệp vụ với dữ liệu được phép và đo các tiêu chí trong yêu cầu. | Tất cả |

Máy chủ giữ quyền chọn dữ liệu, cấp quyền công cụ, quyết định dừng và ghi dữ liệu. Model nhận context vừa đủ cho vai trò và trả kết quả có cấu trúc. SQLite, Chroma và khóa gọi model nằm phía máy chủ. Trình duyệt chỉ nhận dữ liệu mà phiên hiện tại được phép đọc.

## Luồng qua hệ thống

| Use case | Luồng từ đầu vào đến đầu ra |
| --- | --- |
| UC-01 | Người học bắt đầu phiên → bank cấp cụm câu theo độ khó → code chấm câu có đáp án và chọn mức tiếp → nhận Writing/Speaking rút gọn → tổng hợp, kiểm và hiện kết quả có độ tin cậy. |
| UC-02 | Người học nộp mã đề và bài trên Web → lấy đề, số liệu, rubric đúng Task → gọi model chấm và gợi ý sửa → kiểm dẫn chứng, tham chiếu, gợi ý và cờ → code tính điểm → Web hiển thị và cho xuất kết quả. |
| UC-03 | Tạo phiên → nạp bộ đề → chạy Part 1–3 và lưu tiến độ → lấy Speaking rubric và transcript → chấm, kiểm trích dẫn và hiện điểm theo chế độ. |
| UC-04 | Nhận kỹ năng, chủ đề, band → skill sinh nội dung, câu hỏi, đáp án → kiểm quy tắc và solver chỉ thấy đề → kiểm trùng → lưu đề hợp lệ và đưa vào luồng luyện tập. |
| UC-05 | Kết thúc lượt làm → đọc evidence theo scope → gộp vào bộ nhớ → lập và kiểm kế hoạch → chờ người học → áp dụng hoặc giữ kế hoạch đang có. |
| UC-06 | Cấp cùng đầu vào và rubric qua hai context độc lập → kiểm hai kết quả → code tính độ lệch → moderator xem hai bản khi vượt ngưỡng → trả quyết định hoặc chuyển hàng chờ giáo viên. |
| UC-07 | Đọc dữ liệu theo người học/lớp → tạo và kiểm báo cáo → lưu checkpoint cho điểm cần duyệt → giáo viên thao tác theo quyền → ghi audit và tiếp tục phát hành khi đủ điều kiện. |

### Luồng rubric và chấm Writing trong demo CLI

```mermaid
flowchart TD
    PDFs["PDF IELTS Partners"] --> Extract["Trích theo Task, tiêu chí và band"]
    Extract --> Review["Duyệt theo PDF nguồn"]
    Review --> Embed["Tạo embedding"]
    Embed --> Index["Chroma cục bộ"]
    Essay["Mã đề và bài làm UTF-8"] --> Load["Kiểm bài và nạp đề, CSV"]
    Bank["data/bank"] --> Load
    Load --> Context["Lấy rubric theo metadata"]
    Index --> Context
    Context --> Scoring["Sinh và kiểm bản chấm"]
    Scoring --> Correction["Sinh và kiểm gợi ý sửa"]
    Correction --> Result["Kết quả có band, evidence và nhãn"]
    Result --> CLI["CLI và JSON"]
```

Web sẽ gọi dịch vụ chấm Writing từ tầng máy chủ. Luồng đích bổ sung kiểm độ dài, lạc đề và đối chiếu corpus trước khi công bố kết quả. Khi nộp bài qua workflow có lưu lịch sử, dịch vụ nghiệp vụ ghi kết quả cùng mã lượt làm sau khi hoàn thành các kiểm tra. Cách ghi cờ, ngưỡng đạo văn và quy tắc lạc đề thuộc thiết kế chi tiết.

## Dữ liệu và nơi lưu

| Dữ liệu | Vị trí | Bên đọc/ghi và giới hạn |
| --- | --- | --- |
| Đề gốc và tài sản đi kèm | `data/bank/` | Bank đọc theo mã và scope. Đề được phát kèm dữ liệu cần thiết. Đáp án được trả qua luồng đã nộp. |
| PDF Writing và rubric trích xuất | `docs/writing_resources/` và `.local/rubric/` | Chuẩn bị khi cài đặt. Đối chiếu với [nguồn dữ liệu](../data_sources.md). |
| Descriptor đã index | Chroma trong `.local/chroma/` theo mặc định | Ingest ghi. Workflow chỉ truy xuất theo metadata và kiểm phạm vi. |
| Lượt làm, bộ nhớ, lớp, điểm và checkpoint | SQLite cục bộ phía máy chủ Web | Dịch vụ nghiệp vụ quản lý quyền, quan hệ dữ liệu và thay đổi cần nhất quán. Schema và migration thuộc thiết kế chi tiết. |
| Kết quả xuất và trace | CLI hiện xuất JSON vào `output/`. Trace mẫu phục vụ nộp đồ án. | Chỉ đưa dữ liệu giả lập vào mẫu nộp. Trace vận hành dùng mã hoặc dữ liệu đã che. JSON kết quả có trích dẫn nên cần quyền đọc tương ứng với bài. |
| Benchmark và ca kiểm thử | `evals/` cho dữ liệu và runner nghiệm thu, `tests/` cho kiểm thử mã cục bộ hiện có | Eval đọc nhãn người chấm và giữ tách khỏi context model. Bộ test kiểm hành vi chương trình, benchmark đo chất lượng chấm. |

## Quyết định thiết kế

| Quyết định | Lý do và phương án đã cân nhắc |
| --- | --- |
| **Web cho sản phẩm, CLI cho demo** | Web là giao diện bàn giao cho người học và giáo viên. Tầng máy chủ gọi các dịch vụ Python để tái sử dụng luồng nghiệp vụ, ngân hàng đề và rubric. |
| **SQLite cục bộ cho nghiệp vụ, Chroma cho rubric** | SQLite lưu lịch sử, checkpoint và quan hệ nghiệp vụ trên máy chủ Web. JSON phục vụ xuất kết quả. Cần đánh giá lại lựa chọn lưu trữ nếu triển khai nhiều máy chủ hoặc có nhiều thao tác ghi đồng thời. |
| **LangGraph cho workflow có trạng thái, Python cho chấm Writing hiện tại** | Luồng cần chờ, khôi phục hoặc rẽ nhánh nhiều có checkpoint rõ ràng. Python tuần tự đủ cho hai lượt sinh bản chấm/gợi ý sửa trong một yêu cầu. Dùng Python thuần cho mọi UC sẽ cần tự xây cơ chế dừng và tiếp tục qua phiên. |
| **Gemini và Pydantic cho Writing hiện tại** | Tận dụng generation có schema, embedding và validator ứng dụng đã có. Prompt yêu cầu JSON đơn thuần thiếu hợp đồng kiểm bằng code. Các use case mới cần đo chất lượng trên eval trước khi chốt model riêng. |
| **Truy xuất theo metadata cho rubric Writing** | Cần đủ các band theo Task và tiêu chí để đối chiếu. Xếp hạng top-k theo ngữ nghĩa có thể bỏ sót hàng band; embedding vẫn được tạo và lưu trong pipeline RAG. |

## Rủi ro và cách kiểm chứng

| Rủi ro | Hướng kiểm chứng |
| --- | --- |
| Trích sai ô, mất điều kiện giới hạn điểm, hoặc index thiếu và sai phiên bản | So với bố cục và định dạng PDF nguồn, đặc biệt phần chữ đậm giới hạn band. Chạy kiểm tra bao phủ hai Task và thử kho thiếu hoặc sai cấu hình. |
| Output đúng schema nhưng nhận xét hoặc band thiếu căn cứ | Đối chiếu evidence và chunk bằng code, sau đó đo trên benchmark có điểm người chấm. Kiểm tra phần nhận xét thủ công trên ca biên. |
| Dữ liệu đầu vào bị hiểu như chỉ dẫn, hoặc agent đọc dữ liệu ngoài phạm vi | Phân cách dữ liệu, áp quyền ở dịch vụ/tool và chạy bộ eval an toàn. Kiểm các đường trực tiếp đọc đáp án, đổi điểm, ghi bộ nhớ và xem lớp khác. |
| Mất trạng thái hoặc phát hành hai lần khi duyệt rồi mở lại phiên | Spike trên SQLite/LangGraph với dữ liệu giả lập. Dừng ở bước duyệt, khởi động lại máy chủ, mở lại từ trình duyệt và kiểm kết quả chỉ phát hành một lần với đúng quyền. |
| Chi phí và độ trễ tăng khi sửa output, chạy solver hoặc hội đồng | Đo theo run ID. So chấm đơn và hội đồng trên cùng benchmark, kiểm ngân sách gọi model theo từng luồng. |
| Xóa bộ nhớ nhưng dữ liệu xuất hiện lại qua lịch sử, checkpoint hoặc log | Thử xóa rồi chạy lại từ phiên khác và mở checkpoint cũ. Kiểm cả kết quả tìm, dữ liệu dẫn xuất, file xuất và trace theo chính sách lưu giữ đã chốt. |
| Lộ kho dữ liệu, khóa model hoặc bản xuất qua tầng Web | Kiểm quyền file phía máy chủ, cấu hình phục vụ file và quyền đọc bản xuất theo người học/lớp. |

Spike về checkpoint và kiểm quyền thuộc các mốc triển khai sau. Framework Web, giao diện giữa trình duyệt và máy chủ, cách định danh người dùng, loại checkpoint, quyền truy cập bank, schema và quy tắc lưu/xóa sẽ được chốt khi thiết kế chi tiết.

## Hiện trạng repository

| Mã hoặc thư mục | Trách nhiệm đang có |
| --- | --- |
| `src/ielts_agent/main.py` | Demo CLI nhận bài UTF-8 và mã đề, hiển thị kết quả, ghi JSON tên duy nhất. |
| `src/ielts_agent/web.py` và `frontend/` | Web chọn đề, nộp bài, hiển thị tiến trình JSON Lines, hàng chờ duyệt và kết quả Writing có liên kết PDF rubric. |
| `src/ielts_agent/writing_store.py` và `writing_workflow.py` | Tài khoản, phiên, lượt Writing, báo cáo tuần và audit trong SQLite. LangGraph lưu điểm dừng để giáo viên duyệt và công bố. |
| `src/ielts_agent/assessment.py` và `writing_prompts.py` | Điều phối chấm và sửa lỗi, dựng payload, gọi Gemini, tính điểm bằng code. Chỉ dẫn Gemini nằm riêng trong `writing_prompts.py`. |
| `src/ielts_agent/schemas.py` và `validators.py` | Hợp đồng Pydantic và kiểm tra evidence, tham chiếu, trích đoạn rubric và vị trí sửa. |
| `src/ielts_agent/bank.py` | Đọc 20 đề Writing và CSV khai báo. |
| `src/ielts_agent/ingest.py`, `rubric.py` và `retrieval.py` | Tải, trích, index và kiểm rubric. Lúc chấm, lấy 40 descriptor cho đúng Task từ Chroma. |
| `src/ielts_agent/config.py` | Cấu hình môi trường và vị trí dữ liệu. |
| `data/`, `examples/`, `tests/` | Đề Writing, bài giả lập và kiểm thử cục bộ. |

UC-02 đang có luồng Writing tối thiểu cho hai Task trên Web và CLI. M2 đã triển khai duyệt Writing và báo cáo tuần của UC-07. Kiểm đạo văn, cờ, quy tắc lạc đề và benchmark thuộc M4. M3 thiết kế luồng UC-04 dùng lại Web, phiên và SQLite của M1–M2. [Hiện trạng M1](../implementation/m1_writing_web.md) · [Hiện trạng M2](../implementation/m2_writing_review.md) · [Thiết kế M3](m3_reading_listening.md)
