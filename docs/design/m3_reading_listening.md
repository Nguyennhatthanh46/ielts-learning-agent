# Thiết kế chi tiết M3 Reading và Listening

M3 bổ sung [UC-04](../requirements.md#uc-04--sinh-bài-reading-và-listening-có-kiểm-chứng) vào Web. Người học chọn đề trong bank hoặc yêu cầu sinh đề, làm bài, xác nhận nộp rồi xem điểm và dẫn chứng. Sau đó chạy lại ba luồng UC-02, UC-07 và UC-04 trên cùng bản Web theo [kế hoạch M3](../plan.md#m3--reading-listening-và-demo-ba-use-case).

## Hiện trạng và phần dùng lại

- FastAPI và React/Vite/TypeScript đã chạy luồng Writing của M1–M2. Dùng lại phiên đăng nhập, quyền `learner`, kiểm origin và SQLite nghiệp vụ. Điểm Writing vẫn đi qua luồng giáo viên duyệt. [Hiện trạng M2](../implementation/m2_writing_review.md)
- Bank trong repo hiện gồm 20 đề Writing. M3 cần chuẩn bị riêng đề Reading/Listening và bộ nhãn kiểm chứng UC-04. Chroma hiện phục vụ rubric Writing. [Nguồn dữ liệu](../data_sources.md)
- Dùng Google GenAI SDK hiện có. `IELTS_PRACTICE_MODEL_ID` cấu hình model cho cả sinh và giải độc lập, mặc định `gemini-3.8-flash`. Bước sinh dùng mức suy luận thấp với model này, bước giải dùng mức mặc định của nhà cung cấp. Mỗi bước gọi riêng với schema Pydantic. M3 điều phối các lượt gọi bằng Python với số lần thử hữu hạn. [Gemini Generate Content](https://ai.google.dev/api/generate-content)

## Phạm vi đã chốt

Listening dùng audio TTS khi làm bài và hiện transcript sau khi nộp. Script là độc thoại hoặc hội thoại tối đa hai người với nhãn ở đầu mỗi lượt nói. Người học chọn kỹ năng, một chủ đề trong danh sách và band mục tiêu. Danh sách ban đầu có môi trường, giao thông đô thị và học tập/công việc. Backend từ chối mã chủ đề ngoài danh sách trước khi gọi model. `target_band` dùng thang 0–9, bước 0,5 như metadata bank hiện có. Kết quả bài luyện hiển thị số câu đúng trên tổng số câu.

M3 dùng ba dạng câu hỏi **True/False/Not Given**, **Multiple Choice** và **Sentence Completion**. Bản phát hành có 8–13 câu và đủ cả ba dạng. Reading dài 600–900 từ. Listening dùng script 400–700 từ và xếp True/False/Not Given thành nhóm bài luyện bổ trợ. Bank Listening ưu tiên 10 câu cho mỗi script seed để thuận tiện khi nghiệm thu. [Quy tắc xây đề M3](../plan.md#quy-tắc-xây-đề-m3) · [Yêu cầu dữ liệu](../requirements.md#dữ-liệu-và-nguồn)

## Hợp đồng bài và đáp án

| Dữ liệu | Hợp đồng |
| --- | --- |
| Bài | `item_id`, `skill: reading/listening`, `topic`, `target_band`, `title`, `text` (bài đọc hoặc script), `questions`. Mỗi câu có ID duy nhất trong bài, `kind` và `prompt`. |
| True/False/Not Given | Đáp án nội bộ thuộc `true/false/not_given`. UI hiển thị nhãn tương ứng. True và False có dẫn chứng nguyên văn. Not Given có `evidence_span: null`. |
| Multiple Choice | Reading có bốn lựa chọn A–D, Listening có ba lựa chọn A–C. Nội dung các lựa chọn phân biệt. Chọn một ID đúng và có dẫn chứng nguyên văn. |
| Sentence Completion | Một chỗ trống và giới hạn 1 hoặc 2 từ. Từ có gạch nối tính là một từ. Đáp án mẫu là một đoạn liên tục nguyên văn trong bài và nằm trong dẫn chứng. |
| Dẫn chứng | Model trả đoạn trích. Code tìm lần xuất hiện nguyên văn đầu tiên và tạo `{quote, start_char, end_char}` theo Unicode code point trên `text`, với vị trí kết thúc loại trừ. |
| Metadata lưu bank | `source`, `license`, `author`, `created_at`, `question_type`, model sinh, model giải, phiên bản prompt và kết quả kiểm theo câu. `question_type` là danh sách dạng câu lấy từ bản đã kiểm, được đối chiếu khi nạp seed. Bài sinh chỉ nhận `llm_generated_verified` sau khi đạt. Bài gốc do dự án tự soạn hoặc sinh và kiểm chứng dùng `CC0-1.0`. |

Schema riêng cho bản nội bộ và bản phát cho người học. Bản phát có thông tin đề, câu hỏi, lựa chọn và giới hạn từ. Reading có văn bản ngay từ đầu. Kết quả sau nộp có khóa đáp án, dẫn chứng, đúng/sai từng câu và trường `transcript` cho Listening. Dùng quy tắc đếm từ `count_words` hiện có cho văn bản và Completion. Chuẩn hóa đáp án Completion của người học bằng NFC, bỏ khoảng trắng đầu/cuối, gộp khoảng trắng liên tiếp và so không phân biệt hoa thường. Khi kiểm đáp án mẫu và dẫn chứng trong bài gốc, so nguyên văn trước khi tính vị trí.

## Pipeline sinh và kiểm chứng

Skill `reading-item-generation` ghi đầu vào, hợp đồng đầu ra và hai lớp kiểm. Dùng một lượt Gemini để sinh ứng viên có đáp án và trích đoạn, rồi tối đa một lượt Gemini riêng để giải tất cả câu còn qua kiểm quy tắc. Solver có prompt riêng, chỉ nhận văn bản và trường công khai của câu hỏi. Có thể dùng cùng model cấu hình hiện tại, với request độc lập và không chuyển khóa đáp án, trích đoạn của bộ sinh hay lịch sử trao đổi.

```mermaid
flowchart LR
    A["Kỹ năng, chủ đề, band"] --> B["Sinh bài và đáp án"]
    B --> C["Kiểm quy tắc bằng code"]
    C --> D["Solver giải từ văn bản và câu hỏi"]
    D --> E["Đối chiếu và giữ câu đạt"]
    E --> F["Kiểm số câu, dạng câu và trùng toàn văn"]
    F -->|"Đạt và là Reading"| G["Lưu bank và trả mã đề"]
    F -->|"Đạt và là Listening"| T["Sinh audio từ script đã kiểm"]
    T --> G
    F -->|"Chưa đạt, còn lượt"| B
    F -->|"Hết lượt"| H["Báo lỗi"]
```

1. **Kiểm quy tắc.** Kiểm schema, độ dài, số câu, ID và số lựa chọn theo kỹ năng. Từng đáp án phải đúng kiểu. Với Completion, kiểm đoạn đáp án nguyên văn, có trong span và không vượt giới hạn từ. Với True/False và Multiple Choice, kiểm span nguyên văn. Loại câu Not Given có span khẳng định hoặc phủ định bằng cách yêu cầu span trống cho mọi câu Not Given. Kiểm vị trí thông tin của Multiple Choice và Sentence Completion theo thứ tự đã ghi trong plan.
2. **Giải độc lập.** Nếu lớp quy tắc đã khiến bài phải sinh lại, bỏ qua lượt solver. Nếu còn đủ điều kiện, solver trả một đáp án và trích đoạn theo ID câu, hoặc đánh dấu không chắc. Code đối chiếu ID, đáp án và tính hợp lệ của span. Loại câu thiếu, không chắc, khác đáp án hoặc dẫn chứng sai. Với Not Given, cần solver độc lập cũng chọn Not Given. Đo độ đúng ngữ nghĩa của bước này bằng tập câu có nhãn người kiểm.
3. **Chốt bài.** Nếu số câu bị loại vượt 20% số câu của ứng viên, hoặc bài còn lại dưới 8 câu hay thiếu một dạng, sinh lại cả bài. Tỷ lệ tính gộp lỗi ở hai lớp. Kiểm lại toàn bộ ràng buộc sau lọc. Bản cấu trúc sai hoặc trùng toàn văn cũng tiêu một lượt thử. Tối đa **1 lượt đầu + 2 lượt sinh lại**, tương ứng tối đa 6 lượt gọi model sinh và giải. Lỗi mạng, thiếu khóa hoặc timeout dùng xử lý lỗi provider hiện có và kết thúc yêu cầu.
4. **Tạo audio Listening.** Sau khi script qua hai lớp kiểm, gọi một lượt Gemini Interactions với model trong `IELTS_PRACTICE_TTS_MODEL_ID`, mặc định `gemini-3.8-flash-lite-tts`. Với hội thoại, gửi riêng từng lượt và gán hai giọng cố định. Lưu WAV cùng đề sau khi TTS thành công. Đề cũ hợp lệ được tạo audio khi người học mở lần đầu. [Gemini TTS một giọng](https://aistudio.google.com/docs/speech-generation#single-speaker) · [Gemini TTS hai giọng](https://aistudio.google.com/docs/speech-generation#multi-speaker)

Kiểm trùng trong bank cùng kỹ năng bằng SHA-256 của toàn văn sau khi thống nhất NFC và dấu xuống dòng. Giữ nguyên hoa thường và dấu câu. Khóa duy nhất trên kỹ năng và hash chặn hai bài trùng được lưu đồng thời. Kết quả mỗi lớp và lý do loại được ghi theo `run_id`, lượt thử và ID câu. Trace theo mã và số lượng, giữ nội dung và khóa đáp án trong dữ liệu nghiệp vụ.

## SQLite và chuẩn bị dữ liệu

Dùng file SQLite nghiệp vụ hiện có và tạo các bảng Practice bằng phần khởi tạo schema. Các bài seed trong `data/bank/reading/` và `data/bank/listening/` chứa bản đã qua cùng bộ kiểm hai lớp và có metadata nguồn. Khi nạp seed, dùng ID ổn định. Bỏ qua bản giống hệt đã có và báo lỗi nếu cùng ID mà nội dung khác, để lượt làm cũ luôn trỏ tới đúng bản đề. Bank có ít nhất 6 bài Reading và 4 script Listening. Các mục Listening có trên hai người nói bị rút khỏi danh sách luyện tập. Kết quả của các lượt đã nộp vẫn truy xuất được theo quyền.

| Bảng | Cột và ràng buộc |
| --- | --- |
| `practice_items` | `id` PK, `skill`, `text_hash`, `payload_json` chứa bài, khóa đáp án, span và metadata đã kiểm. UNIQUE `(skill, text_hash)`. Lưu một lần sau khi cả hai lớp kiểm đạt. |
| `practice_attempts` | `id` PK, `learner_id` FK đến `users`, `item_id` FK đến `practice_items`, `created_at`, `submitted_at`, `answers_json`, `result_json`. `submitted_at` rỗng khi đang làm. Lưu câu trả lời, kết quả và thời gian nộp trong cùng giao dịch. |
| `practice_audio` | `item_id` PK và FK đến `practice_items`, `wav` chứa audio đã tạo. Dùng lại theo mã đề để tránh gọi TTS cho mỗi lượt làm. |

Tách bộ ≥40 câu do người kiểm khỏi bank phát hành và prompt. Lưu cho từng ca khóa đối chiếu, trạng thái ứng viên đúng/sai và căn cứ gán nhãn. Bộ phải có cả đáp án hợp lệ và đáp án cố tình sai. Kiểm kê nguồn, tác giả và quyền sử dụng trong `docs/data_sources.md` khi thêm dữ liệu thực tế.

## API và giao diện

Thêm một trang **Practice** trong giao diện người học. Dùng lại phiên `learner` từ M2. Tầng API kiểm origin ở yêu cầu ghi và kiểm chủ sở hữu mỗi lần đọc/nộp lượt làm. Hợp đồng lỗi dùng `{error: {code, message}}` như API hiện có.

| Endpoint | Đầu vào và đầu ra |
| --- | --- |
| `GET /api/practice/items` | Trả danh sách đề đã kiểm và danh sách mã/nhãn chủ đề để hiển thị. Danh sách đề chỉ gồm mã, kỹ năng, tiêu đề, chủ đề, band mục tiêu. |
| `POST /api/practice/items/generate` | `{skill, topic, target_band}` → lưu và trả mục tóm tắt đã kiểm. Trang hiển thị đang sinh bài trong lúc chờ. |
| `POST /api/practice/attempts` | `{item_id}` → tạo lượt thuộc người học hiện tại, trả `attempt_id` và bản đề công khai. |
| `GET /api/practice/attempts/{attempt_id}` | Trả đề và trạng thái cho chủ lượt làm. Với lượt đã nộp, kèm kết quả đã lưu. |
| `POST /api/practice/attempts/{attempt_id}/audio` | Kiểm chủ lượt làm và trả `audio/wav` cho Listening. Tạo audio cho đề cũ nếu cần. |
| `POST /api/practice/attempts/{attempt_id}/submit` | Sau khi người học xác nhận, gửi `{answers: {question_id: value}}` → `{attempt_id, correct_count, total_questions, results}` và `transcript` cho Listening. Mỗi dòng kết quả gồm `question_id, submitted_answer, correct_answer, is_correct, evidence_span`. Câu bỏ trống tính sai. |

ID câu lạ hoặc giá trị sai kiểu trả 422 và giữ lượt đang làm. Lượt của người khác trả 404. Nộp lại cùng dữ liệu trả kết quả đã lưu, sửa đáp án sau nộp trả 409. Kiểm và lưu nộp bài trong giao dịch để hai yêu cầu đồng thời chỉ tạo một kết quả. Các đường đọc trước nộp dùng bản công khai riêng ở backend. Chấm câu khách quan bằng code trên đáp án đã lưu. API sinh bài trả 422 cho tham số ngoài phạm vi, 503 khi provider không sẵn sàng và 502 khi hết lượt mà bài vẫn chưa qua kiểm chứng.

## Kiểm thử và nghiệm thu

| Ca | Kết quả cần chứng minh |
| --- | --- |
| Reading band 6.0 và Listening Completion | Bài đúng độ dài, 8–13 câu, đủ ba dạng. Kiểm Multiple Choice có bốn lựa chọn ở Reading và ba ở Listening. Kiểm thứ tự theo dẫn chứng và ca Listening Completion tối đa hai từ. Hai lớp kiểm đạt, bank lưu trace và metadata. |
| Đáp án và dẫn chứng sai | Solver bắt ca T/F/NG có khóa sai. Code loại Completion quá số từ và span sai. Kiểm trường hợp solver không chắc và Not Given có span. |
| Ngân sách thử và trùng toàn văn | Loại đúng 20% vẫn có thể nhận nếu đủ ràng buộc. Vượt 20%, thiếu dạng hoặc dưới 8 câu phải sinh lại. Chặn văn bản trùng toàn phần, dừng đúng sau tối đa hai lượt sinh lại. |
| Chủ đề và lỗi phụ thuộc | Mã chủ đề ngoài danh sách bị từ chối trước lượt gọi model. Lỗi provider hoặc hết lượt không tạo đề trong bank. |
| Quyền và nộp bài | Đọc danh sách, đề và lượt đang làm không trả khóa đáp án. Người khác không đọc/nộp được lượt. Nộp đúng quyền trả kết quả có span, nộp lặp giữ kết quả. |
| Audio Listening | Sinh WAV cho độc thoại và hội thoại hai người. Lỗi TTS trả 503 và đề mới chỉ xuất hiện khi đã có audio. Kiểm quyền tải audio, mở lại WAV đã lưu và chỉ trả transcript sau nộp. |
| Eval có nhãn | Chạy hai lớp trên ≥40 câu. Đo số câu sai bị loại / số câu sai và số câu đúng bị loại / số câu đúng. Đạt tương ứng ≥85% và ≤15%. Lưu mẫu số, model, phiên bản prompt và kết quả. |
| Demo tích hợp M3.4 | Demo UC-04 với Reading và Listening trên Web. Chạy lại UC-02 với trích dẫn PDF và UC-07 với checkpoint, khởi động lại, giáo viên đúng lớp duyệt và công bố một lần. Đối chiếu bốn mục trong [checklist M3](../plan.md#tiêu-chí-demo-đến-hết-m3). |

M3.1 chuẩn bị đề và nhãn. Chủ dự án sẽ cung cấp bộ câu có đáp án do người kiểm xác nhận theo yêu cầu đề bài gốc. Bộ này dùng để tính hai tỷ lệ nghiệm thu UC-04. M3.2 triển khai skill và pipeline. M3.3 nối API, giao diện, lưu lượt làm và chạy eval UC-04. M3.4 chạy smoke test với model thật trên dữ liệu giả lập và demo tích hợp. Giữ test Web mới trong `web_tests/` và `frontend/test/` theo cách quản lý hiện có.
