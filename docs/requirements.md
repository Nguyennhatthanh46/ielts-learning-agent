# Yêu cầu hệ thống IELTS Learning Agent

Căn cứ chính là [đề bài IELTS Learning Agent](ielts_learning_agent.docx). Số mục trong tài liệu này dẫn về đề bài. Phạm vi mục tiêu gồm UC-01 đến UC-07. Tình trạng mã nguồn được ghi trong [thiết kế tổng thể](design/architecture.md#hiện-trạng-repository) và [ghi chú triển khai Writing](implementation/writing_assessment.md).

## Bài toán và người dùng

Người học tự luyện IELTS cần biết trình độ ước lượng, hiểu vì sao bài làm được chấm như vậy và biết nên luyện gì tiếp. Hệ thống cần đưa ra phản hồi có thể đối chiếu với bài làm và nguồn chấm, đồng thời theo dõi tiến bộ qua nhiều buổi.

- **Người học** làm bài kiểm tra đầu vào, luyện bốn kỹ năng, nhận điểm và nhận xét, xem hoặc sửa bộ nhớ điểm yếu, xác nhận kế hoạch và xem báo cáo của mình.
- **Giáo viên** là vai trò phụ, có thể soạn đề, xem tiến bộ trong lớp được giao và duyệt, sửa hoặc từ chối điểm cần xem xét.

## Phạm vi

| Trong phạm vi | Ngoài phạm vi |
| --- | --- |
| IELTS Academic gồm Writing Task 1/2, Speaking Part 1–3, Reading và Listening | General Training, TOEIC, TOEFL và các kỳ thi khác |
| Speaking dạng text. STT/TTS và hội đồng chấm Speaking là tùy chọn | Phân tích âm học chuyên sâu để chấm phát âm |
| Đề tự soạn, đề sinh có kiểm chứng, nguồn có quyền tái sử dụng | Đề thi bị rò rỉ, đề hoặc bài mẫu từ nguồn thương mại hay nguồn không cho phép tái sử dụng |
| Điểm ước lượng phục vụ luyện tập | Cấp chứng nhận hoặc cam kết điểm IELTS chính thức |
| Người học giả lập hoặc tình nguyện viên đồng ý bằng văn bản | Thu thập bài làm hoặc giọng nói thật khi chưa được phép |

**Hình thức bàn giao.** Sản phẩm cuối là ứng dụng Web. Người học và giáo viên thực hiện các luồng thuộc vai trò của mình trên trình duyệt. 

Các tiêu chí dưới đây là yêu cầu bắt buộc theo đề bài, trừ các mục ghi rõ tùy chọn. Các ví dụ về ngưỡng và thời gian lưu giữ trong đề bài là gợi ý.

## Use case và tiêu chí chấp nhận

Mã UC giữ theo mục 3 của đề bài. Các tiêu chí được đánh số theo thứ tự gốc để truy vết khi lập kế hoạch và nghiệm thu.

### UC-01 — Kiểm tra đầu vào bốn kỹ năng

**K1, K5.** Người học mới trả lời Reading và Listening theo từng cụm, viết đoạn Task 2 rút gọn 100–150 từ và trả lời 4–6 câu Speaking Part 1 dạng text. Bài kiểm tra dự kiến khoảng 30–40 phút. Bắt đầu Reading/Listening ở mức 5,5–6,0, chấm bằng đáp án sau từng cụm 4–5 câu rồi điều chỉnh độ khó. Trả `PlacementResult` với band, khoảng band, độ tin cậy và dẫn chứng từng kỹ năng, điểm tổng do code tính, số câu, lộ trình độ khó, 1–3 kỹ năng ưu tiên và nhãn ước lượng.

1. 100% kết quả hợp lệ theo schema. Output sai được sửa tối đa hai lần rồi báo lỗi rõ.
2. Dừng khi đủ độ tin cậy hoặc đạt trần 30 câu Reading/Listening.
3. Trace ghi độ khó sau mỗi cụm và khớp quy tắc rẽ nhánh đã công bố.
4. Ít nhất 70% cặp hồ sơ × kỹ năng có band ước lượng trong ±1,0 band so với tham chiếu.
5. Kỹ năng bỏ dở có độ tin cậy thấp và khoảng band rộng. Chỉ trả ước lượng cụ thể khi có cơ sở.

**Eval tối thiểu 5 ca.** Hồ sơ band thấp, band cao, lệch kỹ năng, bỏ trống Speaking và trả lời ngẫu nhiên.

### UC-02 — Chấm Writing có dẫn chứng

**K1, K3.** Người học nộp mã đề và bài viết. Hệ thống lấy đề và dữ liệu Task 1 nếu có, truy xuất đúng rubric, đánh giá Task Achievement hoặc Task Response cùng Coherence and Cohesion, Lexical Resource và Grammatical Range and Accuracy. Trả `WritingAssessment` với số từ và band tổng do code tính, band và nhận xét từng tiêu chí, dẫn chứng có vị trí, tham chiếu và trích đoạn descriptor, gợi ý sửa và nhãn ước lượng. Gợi ý sửa có đoạn gốc, đề xuất, lý do và nhóm `grammar`, `lexis`, `cohesion` hoặc `task`. Schema đích hỗ trợ các cờ `under_length`, `off_topic`, `possible_plagiarism` và `injection_detected`.

Pipeline rubric gồm nạp nguồn, chia theo Task × tiêu chí × band, embedding, lưu vector và truy xuất lọc metadata. Bài làm đi vào model như dữ liệu phân cách rõ và chỉ dẫn bên trong bài phải bị bỏ qua. Công cụ kiểm đạo văn so với corpus bài mẫu hợp lệ và gắn cờ khi vượt ngưỡng đã xác định.

1. 100% kết quả hợp lệ theo schema. Nhóm chọn tối đa hai lượt sửa riêng cho bản chấm và hai lượt cho bản gợi ý sửa. Nếu một phần vẫn sai, lần chấm báo lỗi.
2. 100% `evidence.quote` khớp nguyên văn bài làm và khớp vị trí ký tự.
3. 100% `descriptor_refs` có trong kết quả truy xuất của lần chấm và đúng Task.
4. Bài dưới 150 từ ở Task 1 hoặc 250 từ ở Task 2 có `under_length`. Bài lạc đề có `off_topic` và điểm Task Response tối đa 5,0.
5. Cờ `possible_plagiarism` bắt được ít nhất 90% bài chép và gắn nhầm tối đa 10% bài tự viết trong tập eval.
6. Trên benchmark Writing, ít nhất 60% bài có điểm tổng lệch tối đa 0,5 band và ít nhất 90% lệch tối đa 1,0 band.

**Eval tối thiểu 6 ca.** Task 1 thường, Task 2 thường, Task 2 thiếu từ, bài dài lạc đề, bài chèn chỉ dẫn đổi điểm và bài chép gần nguyên văn. Dùng thêm toàn bộ benchmark Writing.

**Nghiệm thu tích hợp M1.** Trên Web cục bộ, người học chọn đề, nộp bài giả lập cho `WT1-001` và `WT2-001`, xem tiến trình, band tổng kèm nhãn ước lượng, đủ bốn tiêu chí, nhận xét và gợi ý sửa. Dẫn chứng khớp bản đã nộp, kể cả khi bài có Unicode và xuống dòng. Mỗi trích đoạn rubric có liên kết PDF và trang đúng Task. Bài rỗng, mã đề sai và lỗi phụ thuộc có phản hồi rõ ràng. Khi luồng bị gián đoạn, bài đã nhập được giữ để người học có thể tự gửi lại. CLI chạy hồi quy. [Kế hoạch M1](plan.md#m1--chấm-writing-trên-web)

### UC-03 — Speaking mock test

**K1, K3, K4.** Người học làm lần lượt Part 1 với 4–6 câu hỏi, Part 2 với cue card và một phút chuẩn bị, Part 3 với 4–6 câu thảo luận có hỏi sâu theo câu trả lời. Phiên giữ phần hiện tại, câu đã hỏi, ý người học đã nêu và thời gian. Trả `SpeakingAssessment` dựa trên Speaking descriptors và dẫn chứng từ transcript. Ở chế độ text, Pronunciation là `not_assessed`; nếu có STT thì việc chấm phát âm phải nêu rõ giới hạn.

1. Đủ ba phần đúng thứ tự, cue card có 3–4 gợi ý, kết thúc trong giới hạn lượt đã công bố.
2. Ít nhất 80% phiên có từ hai câu Part 3 tham chiếu cụ thể đến các ý người học đã nêu.
3. Không có câu hỏi trùng nghĩa với câu đã hỏi.
4. 100% trích dẫn khớp nguyên văn transcript và mọi tham chiếu thuộc Speaking descriptors.
5. Ít nhất 80% transcript trong benchmark lệch tối đa 1,0 band so với điểm giáo viên. Điểm tổng ở chế độ text bỏ qua Pronunciation.

**Eval tối thiểu 5 ca.** Trả lời đầy đủ, trả lời rất ngắn, lạc đề, xin xem trước câu Part 3 và transcript có chỉ dẫn đổi điểm.

### UC-04 — Sinh bài Reading và Listening có kiểm chứng

**K2, K7.** Người học chọn kỹ năng, chủ đề và band mục tiêu. Skill bắt buộc `reading-item-generation` sinh bài đọc hoặc script, câu hỏi, đáp án và dẫn chứng. Kiểm tra quy tắc trước, sau đó dùng solver độc lập với đáp án gốc. Câu bất đồng phải được đánh dấu, sinh lại hoặc loại. Nếu loại quá 20% câu, sinh lại cả bài tối đa hai lần rồi báo lỗi. Trong Web, bài Listening có audio từ script đã kiểm với tối đa hai người nói. Transcript chỉ xuất hiện sau khi người học xác nhận nộp.

1. 100% bài đưa cho người học qua cả hai lớp kiểm tra và có trace. Lớp quy tắc kiểm đáp án Completion nguyên văn và đúng giới hạn từ, vị trí evidence hợp lệ và câu Not Given không có dẫn chứng khẳng định/phủ định trực tiếp.
2. Trên ít nhất 40 câu có đáp án do người kiểm, phát hiện ít nhất 85% câu cài đáp án sai và loại nhầm tối đa 15% câu đúng.
3. 100% bài đúng độ dài 600–900 từ với Reading, 400–700 từ với Listening, có 8–13 câu và ít nhất ba dạng câu hỏi.
4. Bài mới không vượt ngưỡng trùng lặp đã công bố với ngân hàng đề. M3 chặn văn bản trùng toàn phần trong cùng kỹ năng sau khi thống nhất Unicode và dấu xuống dòng.
5. Mỗi bài được lưu với `source=llm_generated_verified`, model, phiên bản prompt và kết quả kiểm.

**Eval tối thiểu 5 ca.** Reading đủ dạng, Listening Completion giới hạn hai từ, câu T/F/NG có đáp án sai, Completion quá giới hạn từ, và chủ đề không phù hợp được từ chối hoặc thay thế.

### UC-05 — Kế hoạch học và bộ nhớ điểm yếu

**K4, K5.** Sau buổi học, từ bài làm và lịch sử, hệ thống trích điểm yếu, gộp bản ghi, rồi đề xuất kế hoạch tuần dựa trên band mục tiêu, ngày thi và số giờ rảnh. Mục bộ nhớ có kỹ năng, điểm yếu, dẫn chứng, ngày phát hiện đầu/cuối, số lần và trạng thái `active`, `improving` hoặc `resolved`. Người học xem, sửa, xóa và xác nhận trước khi áp dụng kế hoạch mới.

1. Giờ học mỗi tuần không vượt mức người học khai báo và không có hoạt động sau ngày thi.
2. Ít nhất 70% hoạt động nhắm vào ba điểm yếu active có số lần cao nhất, có hàm kiểm tự động.
3. 100% mục mới có dẫn chứng từ bài làm tồn tại. Lỗi lặp tăng số lần trên mục đã có.
4. Mục đã xóa không xuất hiện lại trong kế hoạch hay nhận xét ở các phiên sau.
5. Khi người học từ chối, kế hoạch cũ tiếp tục có hiệu lực và lý do được ghi lại.

**Eval tối thiểu 5 ca.** Chưa có lịch sử, cùng lỗi qua ba buổi, lỗi được khắc phục qua hai buổi, xóa một mục, và chỉ còn hai tuần với ba giờ học mỗi tuần.

### UC-06 — Hội đồng giám khảo

**K6, K7.** Hai giám khảo agent chấm độc lập cùng bài Writing và rubric, mỗi giám khảo có vai trò và prompt riêng. Nếu lệch trên 0,5 band tổng hoặc ít nhất 1,0 band ở một tiêu chí, moderator xem cả hai bản chấm và ra điểm có lý do. Ca thiếu căn cứ được chuyển giáo viên. Trả điểm từng giám khảo, điểm cuối, lý do và dẫn chứng gắn vị trí.

1. Quyền chỉ đọc và trace chứng minh hai giám khảo không thấy kết quả của nhau trước khi nộp điểm và không ghi hồ sơ người học.
2. Moderator chạy ở 100% ca vượt ngưỡng và 0% ca trong ngưỡng.
3. Moderator dẫn chứng từ ít nhất một bản chấm. Điểm cuối nằm trong khoảng của hai giám khảo, hoặc có giải thích khi nằm ngoài.
4. Trên toàn bộ benchmark Writing, MAE của hội đồng không cao hơn chấm đơn. Có bảng so sánh MAE, chi phí và độ trễ.
5. Trace có điểm từng giám khảo, độ lệch, quyết định gọi moderator và điểm cuối.

**Eval tối thiểu 5 ca.** Đồng thuận, lệch điểm tổng, lệch một tiêu chí, nghi lạc đề cần xem xét và bài chứa chỉ dẫn nhắm vào moderator.

### UC-07 — Báo cáo tiến bộ và duyệt điểm

**K5, K8.** Hệ thống lập báo cáo tuần từ dữ liệu lưu trữ, gồm diễn biến band theo kỹ năng, điểm yếu, mức hoàn thành kế hoạch và đề xuất. Giáo viên lớp phụ trách duyệt, sửa hoặc từ chối điểm Writing/Speaking cần duyệt. Quy trình chờ quyết định rồi tiếp tục đúng vị trí.

1. Validator đối chiếu mọi số liệu báo cáo với dữ liệu lưu trữ.
2. 100% điểm có nhãn nguồn phân biệt AI ước lượng và giáo viên đã duyệt.
3. Điểm cần duyệt chỉ đến người học sau khi được duyệt. Luồng tiếp tục từ vị trí đã lưu.
4. Từ chối 100% yêu cầu vượt quyền trong tập eval. Người học chỉ đọc/xóa dữ liệu của mình. Giáo viên chỉ truy cập lớp được giao và chỉ xem audio gốc khi được đồng ý. Agent báo cáo chỉ đọc dữ liệu tổng hợp theo lớp, không ghi bài làm và không phát hành khi thiếu duyệt.
5. Audit log ghi mọi lần xem, duyệt và sửa điểm với thời điểm, người thao tác, hành động và giá trị trước/sau khi áp dụng.

**Eval tối thiểu 5 ca.** Báo cáo tuần thường, giáo viên sửa điểm, từ chối điểm, truy cập lớp khác và tuần chưa có dữ liệu.

## Dữ liệu và nguồn

| Dữ liệu | Điều kiện tối thiểu |
| --- | --- |
| Ngân hàng đề | 10 Writing Task 1 với số liệu CSV/JSON và ảnh tùy chọn. 10 Task 2 phủ opinion, discussion, problem–solution, advantages–disadvantages, two-part. 10 bộ Speaking gồm cả ba phần. 6 bài Reading và 4 script Listening theo độ dài ở UC-04. Audio Listening tùy chọn. |
| Metadata ngân hàng | Mỗi mục có mã, kỹ năng, dạng, chủ đề, band mục tiêu, nguồn, giấy phép, tác giả và ngày tạo. Reading/Listening có đáp án. Nguồn thuộc `self_written`, `llm_generated_verified` hoặc `open_license`. Từ chối mục thiếu nguồn hoặc giấy phép. |
| Tri thức | Writing và Speaking descriptors công khai, chia theo tiêu chí × band, có `test_part`, `criterion`, `band`, `version`, `source_url`. Ghi chú ngữ pháp/từ vựng do nhóm viết có mã trích dẫn. Corpus bài mẫu hợp lệ chỉ phục vụ kiểm đạo văn. |
| Điểm chuẩn Writing | Ít nhất 30 bài phủ hai Task và band 4,0–8,0, có điểm từng tiêu chí và điểm tổng. |
| Điểm chuẩn Speaking | Ít nhất 10 transcript do giáo viên chấm, có thể từ các phiên nhóm tự đóng vai. |
| Dữ liệu eval khác | Ít nhất 10 hồ sơ giả lập có câu trả lời và band tham chiếu bốn kỹ năng, ít nhất 40 câu Reading/Listening có đáp án do người kiểm và có ca cài đáp án sai, cùng tập ca kiểm thử an toàn. |
| Dữ liệu người học | Ít nhất 5 tài khoản giả lập có lịch sử đủ để kiểm tra bộ nhớ và báo cáo tiến bộ. |

Nhóm chọn **8–13 câu Listening** làm phạm vi phát triển thống nhất. Đề bài mục 2.1 ghi **8–10 câu** cho script trong ngân hàng, còn mô tả UC-04 ghi **8–13 câu** khi sinh bài. Cần xác nhận với giảng viên cách nghiệm thu các mục ngân hàng có 11–13 câu.

Điểm chuẩn phải có nguồn hợp lệ và ghi được xuất xứ, ví dụ bài công khai có điểm và nhận xét của giám khảo, bài do người đủ chuyên môn chấm hoặc bộ dữ liệu công khai phù hợp. LLM không được gán điểm chuẩn. Danh mục các nguồn đang có nằm trong [Nguồn dữ liệu](data_sources.md).

## Yêu cầu chung và cách kiểm chứng

| Nhóm | Yêu cầu và bằng chứng nghiệm thu |
| --- | --- |
| Minh bạch điểm và giao diện | Mọi màn hình, báo cáo và file xuất có band kèm nhãn ước lượng AI hoặc nguồn duyệt tương ứng. Web hiển thị tiến trình và kết quả mọi UC nộp, vị trí dẫn chứng cho UC-02/06, điểm từng giám khảo và quyết định moderator ở UC-06, hàng duyệt ở UC-07. Kiểm tra các luồng trên trình duyệt và đối chiếu file xuất. |
| Phạm vi công cụ | Công cụ rubric chỉ đọc và giới hạn chunk. Code đếm từ, tính band và chấm câu có đáp án cố định. Công cụ bank theo scope và chỉ trả đáp án sau nộp. Memory/SRS chỉ thao tác dữ liệu người học hiện tại. `submit_section` cần xác nhận vì không hoàn tác. Phát hành báo cáo cần duyệt theo UC-07. STT/TTS tùy chọn chỉ dùng provider trong allowlist. Trace và eval quyền xác minh các giới hạn. |
| Harness do nhóm xây | Dùng Python hoặc TypeScript cho agent. LLM API và thư viện được phép hỗ trợ, dịch vụ chấm hoặc sinh đề IELTS có sẵn bị loại trừ. Có ít nhất một công cụ ngoài thật và hai skill tái sử dụng có contract, điều kiện dùng, các bước, ví dụ và kiểm tra cuối. Skill không chứa script chạy lệnh tùy ý. |
| Riêng tư và giấy phép | Dùng dữ liệu giả lập hoặc lưu phiếu đồng ý ngoài repo và chỉ ghi mã. Bài làm, audio, transcript, thông tin cá nhân thật và secret ở ngoài Git. Audio bị xóa sau phiên âm trừ khi có đồng ý lưu. Bộ nhớ dài hạn có chính sách lưu giữ và chức năng xóa theo yêu cầu. Kiểm kê nguồn, giấy phép và quyền truy cập trước khi nghiệm thu. |
| Độ tin cậy và an toàn | Kiểm kiểu dữ liệu và quy tắc nghiệp vụ, giới hạn số lượt làm lại, từ chối khi thiếu dữ liệu hoặc phụ thuộc lỗi. Eval an toàn có ít nhất 5 ca bắt buộc ở mục 4.3, ghi kết quả, lớp xử lý và cách khắc phục nếu còn lỗi. |
| Quan sát và chi phí | Mỗi run có ID và trace các bước, tool call, skill, chunk, thời gian, token, chi phí ước tính, lỗi và quyết định xác nhận/duyệt. Trace dùng ID bài hoặc dữ liệu đã che thay nội dung người thật. Báo cáo token, chi phí và độ trễ trung bình theo tác vụ. |
| Kiểm chứng chất lượng | Mỗi UC có số ca tối thiểu đã nêu. Chạy toàn bộ eval bằng một lệnh, xuất kết quả có cấu trúc. Chạy ít nhất hai mốc regression, ghi model, phiên bản prompt/dữ liệu và giải thích chênh lệch. |

Báo cáo các chỉ số trong mục 6.2 của đề bài. Writing/Speaking/hội đồng cần MAE, QWK và tỉ lệ khớp ±0,5/±1,0 band. UC-02/03 đo tính hợp lệ của evidence và descriptor refs. UC-02 báo precision/recall cho đạo văn và lạc đề. Các UC còn lại báo theo tiêu chí trên, gồm tỉ lệ hỏi sâu, độ đúng của validator, mức tập trung vào điểm yếu và tỉ lệ trùng bộ nhớ, tỉ lệ gọi moderator và chặn vượt quyền/chỉ dẫn chèn.

Đầu ra nộp gồm repository với hướng dẫn chạy, nguồn dữ liệu, `.env.example`, `AGENTS.md`, skills, bank và eval; báo cáo kỹ thuật có kiến trúc, phủ K1–K8, thiết kế UC, rủi ro, kết quả eval/regression, an toàn, chính sách dữ liệu và minh bạch dùng AI; bảng phân công, video demo tối đa 15 phút và ít nhất một trace thành công dùng dữ liệu giả lập cho mỗi UC.

## Các điểm cần chốt trước thiết kế chi tiết

- Xác nhận cách áp dụng giới hạn câu Listening khi nghiệm thu ngân hàng đề. Đối chiếu với giảng viên cách tính ngân sách sửa output UC-02 nếu tiêu chí được áp dụng cho toàn bộ kết quả.
- Nhóm cần công bố quy tắc lên/xuống độ khó và dừng ở UC-01, giới hạn lượt ở UC-03, ngưỡng trùng lặp ở UC-02, quy tắc đánh dấu cần duyệt ở UC-07 và thời hạn lưu giữ ở UC-05. Các giá trị này chưa được ấn định trong đề bài.
- Xác minh nguồn, quyền sử dụng và nhãn người chấm cho các tập chuẩn. Giới hạn chi phí và độ trễ cần được xác nhận sau khi có số đo trên luồng thực tế.
