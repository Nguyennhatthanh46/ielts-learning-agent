# Kế hoạch phát triển IELTS Learning Agent

Kế hoạch bước 3 của [quy trình 7 bước](project_guide/workflow.md), dựa trên [yêu cầu UC-01 đến UC-07](requirements.md) và [kiến trúc Web](design/architecture.md). M3 là mốc demo ba use case chạy đầu-cuối trên trình duyệt. Nghiệm thu đầy đủ từng UC theo các tiêu chí và bộ eval của mốc tương ứng.

## Thứ tự milestone

Chủ dự án phụ trách toàn bộ milestone và task. Dự án chưa có hạn nộp cụ thể. Thứ tự dưới đây dành cho một người triển khai. Việc tìm nguồn hoặc chờ người chấm có thể khởi động sớm trong khi mốc đang làm tiến triển. Ước lượng **Vừa**, **Lớn** và **Rất lớn** là công sức tương đối, tính cả thiết kế, tích hợp, kiểm thử, sửa lỗi và cập nhật tài liệu. Cập nhật ước lượng sau thiết kế chi tiết.

| Mốc | Đầu ra có thể demo | Phụ thuộc chính | Công sức |
| --- | --- | --- | --- |
| [M1](#m1--chấm-writing-trên-web) | Nộp Writing Task 1 hoặc Task 2 và xem band, dẫn chứng, trích dẫn PDF đúng trang. | Bank và bộ chấm Writing hiện có. | Lớn |
| [M2](#m2--writing-có-giáo-viên-duyệt) | Workflow LangGraph chấm Writing, lưu checkpoint và tiếp tục sau khi giáo viên duyệt. Báo cáo tuần Writing hiển thị điểm đã công bố. | M1 và dữ liệu người học, giáo viên giả lập. | Rất lớn |
| [M3](#m3--reading-listening-và-demo-ba-use-case) | Sinh và làm bài Reading/Listening có kiểm chứng. Demo ba UC và đủ bốn yêu cầu. | Web M1, tài khoản và workflow M2, dữ liệu UC-04. | Rất lớn |
| [M4](#m4--hoàn-thiện-uc-02-và-đo-đường-cơ-sở) | Writing đủ tiêu chí UC-02, có benchmark chấm đơn để so với hội đồng. | Luồng Writing M1–M2, corpus và điểm chuẩn hợp lệ. Thực hiện sau mốc demo M3. | Rất lớn |
| [M5](#m5--speaking-mock-test-dạng-text) | Chạy Speaking Part 1–3, mở lại phiên, xem chấm điểm có dẫn chứng. | Web M1, lưu lượt làm và checkpoint M2, nguồn Speaking. | Lớn |
| [M6](#m6--kiểm-tra-đầu-vào-bốn-kỹ-năng) | Hoàn tất kiểm tra đầu vào bốn kỹ năng và nhận gợi ý ưu tiên. | Chấm Writing M4, bank và chấm đáp án M3, thành phần Speaking M5. | Lớn |
| [M7](#m7--bộ-nhớ-và-kế-hoạch-học) | Từ lịch sử học, tạo và xác nhận kế hoạch tuần, xem/sửa/xóa điểm yếu. | Lượt làm và evidence từ M2–M6. | Lớn |
| [M8](#m8--hội-đồng-giám-khảo-writing) | Xem hai bản chấm độc lập, quyết định moderator và ca chuyển duyệt. | Hàng duyệt M2, bộ chấm và đường cơ sở M4. | Lớn |
| [M9](#m9--hoàn-thiện-báo-cáo-và-giáo-viên-duyệt) | Giáo viên xử lý hàng duyệt Writing/Speaking, người học xem báo cáo đa kỹ năng theo quyền. | Duyệt Writing M2, lịch sử M3–M6, kế hoạch M7 và ca chuyển duyệt M8. | Lớn |
| [M10](#m10--nghiệm-thu-và-bàn-giao-web) | Bản Web chạy ở môi trường đích, kèm minh chứng và hướng dẫn bàn giao. | M1–M9 và các tập eval đã chuẩn bị. | Vừa |

## Tiêu chí demo đến hết M3

| Yêu cầu | Kiểm chứng trên bản Web tích hợp | Mốc tạo bằng chứng |
| --- | --- | --- |
| RAG có trích dẫn nguồn | Mở trích dẫn từ từng tiêu chí Writing và đối chiếu trích đoạn với PDF đúng trang. Kiểm tham chiếu thuộc tập chunk đã truy xuất cho đúng Task. | M1 |
| Lưu state, dừng rồi chạy tiếp | Dừng ở bước chờ duyệt, khởi động lại máy chủ và tiếp tục cùng lượt làm. Đối chiếu mã lượt, quyết định duyệt và dẫn chứng sau công bố. | M2 |
| LangGraph có người duyệt | Giáo viên đúng lớp duyệt trên Web. Người học và giáo viên khác lớp không duyệt được. Kết quả đang chờ chưa xuất hiện ở màn hình kết quả, báo cáo hoặc file xuất của người học. Sau khi duyệt, kiểm một lần công bố và audit. | M2 |
| Ít nhất ba use case chạy được | Demo đầu-cuối UC-02 Writing, UC-07 duyệt và báo cáo tuần Writing, UC-04 sinh và làm bài Reading/Listening có kiểm chứng. | M3 |

M3.4 chạy lại cả bốn ca trên cùng một bản Web. Phạm vi demo UC-02 và UC-07 là các luồng trong bảng. Nghiệm thu đầy đủ của hai UC tương ứng ở M4 và M9.

## Backlog và tiêu chí nghiệm thu

Tất cả task bên dưới bắt đầu ở trạng thái **Chờ làm**. Thứ tự mã trong từng bảng là thứ tự làm mặc định. **Ưu tiên sớm** dành cho phần mở đường cho các task sau hoặc cần thời gian chờ bên ngoài. **Bắt buộc** dành cho phần cần hoàn thành để đóng mốc.

### M1 — Chấm Writing trên Web

**Deliverable.** Một luồng chạy trên trình duyệt cho cả Task 1 và Task 2, tái sử dụng `assess_writing`, bank và Chroma. **Nghiệm thu.** Chạy đầu-cuối với `WT1-001` và `WT2-001`. Cả hai hiển thị đủ bốn tiêu chí, band tổng, nhãn ước lượng, nhận xét và vị trí dẫn chứng. Trích dẫn rubric chứa tham chiếu đúng Task, trích đoạn, liên kết PDF gốc và số trang. Bài trống, mã đề sai và lỗi phụ thuộc có phản hồi rõ, không tạo kết quả thành công. CLI tiếp tục là bản demo có thể chạy hồi quy. Mốc này xác minh tích hợp của phần hiện có của [UC-02](requirements.md#uc-02--chấm-writing-có-dẫn-chứng).

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M1.1 | Ưu tiên sớm | [Thiết kế chi tiết M1](design/m1_writing_web.md) ghi stack FastAPI và React với Vite/TypeScript, contract gửi bài và tiến trình, lỗi, vị trí trích dẫn và ca kiểm thử. |
| M1.2 | Bắt buộc | Nối tầng Web phía máy chủ với bank và bộ chấm. Lấy URL và trang từ metadata của chunk đã truy xuất theo tham chiếu đã kiểm. Secret chỉ dùng phía máy chủ. Test đề sai, bài rỗng, index thiếu và lỗi model. |
| M1.3 | Bắt buộc | Làm màn hình chọn đề, nộp và xem kết quả. Đánh dấu đúng dẫn chứng với cả Unicode và xuống dòng, hiển thị PDF nguồn và trang cho từng trích dẫn rubric. Có trạng thái đang chấm và thông báo lỗi. |
| M1.4 | Bắt buộc | Chạy test tích hợp có phản hồi model giả lập và demo Web cả hai Task với dữ liệu giả lập. Chạy smoke test gọi model thật để kiểm kết nối và rubric. Ghi lệnh tái lập và kiểm hồi quy CLI. Đưa test Web mới vào Git, giữ bộ test hiện có cục bộ. |

M1.1 đã thống nhất thiết kế. M1.2–M1.4 đã triển khai và chạy kiểm thử, chờ review của chủ dự án. [Kết quả kiểm chứng M1](implementation/m1_writing_web.md)

### M2 — Writing có giáo viên duyệt

**Deliverable.** Luồng duyệt và báo cáo tuần Writing của [UC-07](requirements.md#uc-07--báo-cáo-tiến-bộ-và-duyệt-điểm), có LangGraph và checkpoint SQLite. **Nghiệm thu.** Mọi bài Writing nộp qua Web đều vào hàng chờ sau khi chấm thành công. Sau khi khởi động lại máy chủ, giáo viên đúng lớp duyệt và workflow tiếp tục đúng lượt làm. Người học xem được điểm đã công bố kèm nhãn nguồn trong báo cáo tuần Writing. Kiểm quyền, khôi phục trạng thái và số lần công bố theo [tiêu chí demo](#tiêu-chí-demo-đến-hết-m3).


| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M2.1 | Ưu tiên sớm | [Thiết kế chi tiết M2](design/m2_writing_review.md) ghi quy tắc duyệt mọi bài Web, tài khoản giả lập, quyền theo lớp, checkpoint và xử lý yêu cầu duyệt lặp. |
| M2.2 | Bắt buộc | Lưu tài khoản, lớp, lượt làm và trạng thái bằng SQLite. Gắn mã lượt làm ổn định với run ID. Kiểm qua người học và giáo viên giả lập ở hai lớp rằng dữ liệu và file xuất có phạm vi truy cập đúng. |
| M2.3 | Bắt buộc | Bọc bộ chấm Writing trong workflow LangGraph. Lưu checkpoint ở bước chờ duyệt, tích hợp hàng đợi Web và tiếp tục sau quyết định hợp lệ. Công bố một lần và ghi audit. |
| M2.4 | Bắt buộc | Lưu bài gốc, trích dẫn và dữ liệu duyệt để đối chiếu đúng lượt làm sau khi khôi phục checkpoint. |
| M2.5 | Bắt buộc | Tính và đối chiếu báo cáo tuần Writing từ SQLite, gồm điểm đã công bố và nhãn nguồn. Kiểm bài đang chờ vắng mặt trong báo cáo, màn hình kết quả và bản xuất của người học. |
| M2.6 | Bắt buộc | Chạy kịch bản trình duyệt chấm → chờ duyệt → khởi động lại → duyệt → xem báo cáo. Kiểm ca sai vai trò, sai lớp và gửi lặp. Lưu trace đã lọc dữ liệu để dùng lại ở M3. |

M2.2–M2.6 đã triển khai và kiểm thử, chờ chủ dự án review. [Kết quả kiểm chứng M2](implementation/m2_writing_review.md)

### M3 — Reading Listening và demo ba use case

**Deliverable.** Người học sinh hoặc chọn bài Reading/Listening, nộp và xem đáp án có dẫn chứng. Bản Web tích hợp chạy ba UC. **Nghiệm thu.** Đạt [UC-04 tiêu chí 1–5](requirements.md#uc-04--sinh-bài-reading-và-listening-có-kiểm-chứng), tối thiểu năm ca và bank có ít nhất sáu bài Reading, bốn script Listening. Bộ ít nhất 40 câu do người kiểm cho kết quả bắt đáp án sai ≥85% và loại nhầm ≤15%. Đối chiếu [bốn tiêu chí demo](#tiêu-chí-demo-đến-hết-m3) trên cùng bản Web.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M3.1 | Ưu tiên sớm | Soạn 6 bài Reading và 4 script Listening theo [quy tắc xây đề](#quy-tắc-xây-đề-m3). Ghi nguồn, giấy phép, kỹ năng, dạng và band mục tiêu. Chuẩn bị bộ nhãn có cả câu đúng và câu cài đáp án sai. |
| M3.2 | Bắt buộc | Viết skill `reading-item-generation`, validator bằng code, solver độc lập và kiểm trùng. Kiểm cấu trúc theo kỹ năng, thứ tự câu, độ dài, số/dạng câu, đáp án và dẫn chứng. Chỉ lưu bài đạt hai lớp cùng trace và metadata. |
| M3.3 | Bắt buộc | Tích hợp Web chọn bài, làm, xác nhận nộp, chấm đáp án bằng code và lưu lượt làm. Test cả đường gọi trực tiếp để xác nhận người dùng chỉ thấy đáp án sau nộp. Chạy eval UC-04. |
| M3.4 | Bắt buộc | Chạy demo tích hợp UC-02, UC-07 và UC-04 trên trình duyệt. Ghi kịch bản tái lập, trace của lần dừng/tiếp tục và bằng chứng truy cập nguồn rubric. Chạy hồi quy quyền duyệt và công bố từ M2. |

Bank M3.1 đã có sáu bài Reading và bốn script Listening qua hai lớp kiểm. M3.2 đã triển khai skill và pipeline. M3.3 đã tích hợp luồng Practice trên Web. M3.4 đã chạy demo ba use case trên cùng bản Web. Tập ít nhất 40 câu có nhãn người kiểm do chủ dự án cung cấp còn chờ để chạy eval nghiệm thu. [Thiết kế chi tiết M3](design/m3_reading_listening.md) · [Triển khai và kiểm chứng M3](implementation/m3_reading_listening.md)

#### Quy tắc xây đề M3

M3.1 dùng hai trang IELTS chính thức dưới đây để soạn đề. M3.2 đối chiếu cùng nguồn khi viết skill sinh đề và validator.

- [IELTS Academic Reading – Định dạng bài thi và các dạng câu hỏi](https://ielts.org/take-a-test/test-types/ielts-academic-test/ielts-academic-format-reading)
- [IELTS Academic Listening – Định dạng bài thi và các dạng câu hỏi](https://ielts.org/take-a-test/test-types/ielts-academic-test/ielts-academic-format-listening)

Mỗi đề luyện có 8–13 câu và ít nhất ba dạng. Dùng chủ đề trong danh sách đã chốt và nội dung gốc của dự án. Mỗi câu đúng được 1 điểm, kết quả hiển thị số câu đúng trên tổng số câu. Band mục tiêu dùng để chọn độ khó khi soạn hoặc sinh đề.

- **Reading.** Mỗi đề dùng một bài đọc 600–900 từ, viết cho người đọc không chuyên. Giải thích ngắn các thuật ngữ cần để hiểu bài. Phân bổ 6 bài qua các lối viết như tường thuật, mô tả và lập luận. Có ít nhất một bài có lập luận theo trình tự rõ ràng. Dùng True/False/Not Given, Multiple Choice chọn một trong bốn đáp án và Sentence Completion. Xếp câu Multiple Choice và Sentence Completion theo thứ tự thông tin trong từng nhóm. Câu False cần thông tin mâu thuẫn trong bài. Câu Not Given dùng khi bài không đủ thông tin để xác nhận hay bác bỏ.
- **Listening.** Mỗi đề dùng một script 400–700 từ. Bốn script seed lần lượt mô phỏng hội thoại đời thường, độc thoại về sinh hoạt xã hội, hội thoại học tập hoặc đào tạo và độc thoại về chủ đề học thuật. Ưu tiên 10 câu cho mỗi script seed. Xếp Multiple Choice và Sentence Completion theo thứ tự thông tin trong script. Với Multiple Choice chọn một trong ba đáp án. Dùng True/False/Not Given làm nhóm bài luyện bổ trợ để dùng chung cách hiển thị và chấm với Reading.
- **Completion và đáp án.** Ghi rõ giới hạn 1 hoặc 2 từ cho chỗ trống. Đáp án lấy nguyên văn từ bài đọc hoặc script, từ có gạch nối tính là một từ. Chỉ công bố khóa và dẫn chứng sau khi người học nộp bài.

### M4 — Hoàn thiện UC-02 và đo đường cơ sở

**Deliverable.** Web chấm Writing đầy đủ và có đường cơ sở để so với hội đồng. **Nghiệm thu.** Đạt [UC-02 tiêu chí 1–6](requirements.md#uc-02--chấm-writing-có-dẫn-chứng) và tối thiểu sáu ca eval. Benchmark có ít nhất 30 bài hợp lệ, phủ hai Task và band 4,0–8,0. Báo tỉ lệ lệch tối đa 0,5/1,0 band đạt ít nhất 60%/90%, cùng MAE, QWK, chất lượng evidence, descriptor, precision/recall lạc đề và đạo văn. Bản xuất giữ nhãn ước lượng và phạm vi truy cập.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M4.1 | Ưu tiên sớm | Hoàn thiện corpus và benchmark đã bắt đầu tìm từ M1. Mỗi mục có nguồn, quyền dùng và nhãn phù hợp. Kiểm bản trích rubric, gồm điều kiện giới hạn band trong PDF. Có dữ liệu hợp lệ để đo cả bài chép lẫn bài tự viết. |
| M4.2 | Bắt buộc | Bổ sung nhóm gợi ý sửa, cờ, kiểm độ dài/lạc đề và công cụ so corpus. Test trần Task Response, ngưỡng từ hai Task, đoạn trùng và ca bài chứa chỉ dẫn đổi điểm. Chạy hồi quy trích dẫn và công bố điểm qua workflow M2. |
| M4.3 | Bắt buộc | Đóng gói skill chấm Writing để M8 dùng lại. Chốt điều kiện gọi và contract, kiểm các bước, ví dụ, ràng buộc và bước kiểm cuối. |
| M4.4 | Bắt buộc | Mở rộng trace của M2 và bổ sung runner có kết quả máy đọc được. Chạy bộ ca UC-02 và benchmark chấm đơn. Lưu cấu hình model, phiên bản prompt và dữ liệu để M8 tái dùng cùng tập chuẩn. |

### M5 — Speaking mock test dạng text

**Deliverable.** Phiên Speaking qua ba phần, tiếp tục được từ checkpoint, trả kết quả có trích transcript. **Nghiệm thu.** Đạt [UC-03 tiêu chí 1–5](requirements.md#uc-03--speaking-mock-test) và tối thiểu năm ca. Có ít nhất 10 bộ đề và 10 transcript chấm chuẩn. Kiểm tỷ lệ hỏi sâu, không hỏi lặp, tính hợp lệ của evidence và ít nhất 80% transcript lệch không quá 1,0 band.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M5.1 | Ưu tiên sớm | Chuẩn bị Speaking descriptors, bộ đề ba phần và transcript có nhãn hợp lệ. Chốt giới hạn lượt và xác nhận rule dùng rubric cho chế độ text. |
| M5.2 | Bắt buộc | Tái sử dụng nền checkpoint SQLite/LangGraph từ M2 để điều phối Part 1–3 và câu hỏi sâu. Kiểm tiếp tục đúng phần sau khởi động lại, đúng cue card và giới hạn lượt. |
| M5.3 | Bắt buộc | Chấm Speaking, kiểm bằng chứng và hiển thị tiến trình/kết quả trên Web. Pronunciation ở chế độ text là `not_assessed`. Lưu lượt làm có phạm vi truy cập và chạy eval/benchmark. |

### M6 — Kiểm tra đầu vào bốn kỹ năng

**Deliverable.** Người học hoàn thành placement trên Web và nhận band, khoảng band, độ tin cậy và kỹ năng ưu tiên. **Nghiệm thu.** Đạt [UC-01 tiêu chí 1–5](requirements.md#uc-01--kiểm-tra-đầu-vào-bốn-kỹ-năng), tối thiểu năm ca và ít nhất 10 hồ sơ giả lập. Ít nhất 70% cặp hồ sơ × kỹ năng lệch không quá 1,0 band. Reading/Listening dừng đúng trần 30 câu hoặc ngưỡng tin cậy đã công bố.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M6.1 | Ưu tiên sớm | Chốt quy tắc rẽ nhánh, độ tin cậy, chọn câu theo band và dừng. Chuẩn bị hồ sơ tham chiếu và ca bỏ dở. |
| M6.2 | Bắt buộc | Nối chấm Reading/Listening bằng đáp án với bài Writing và Speaking rút gọn. Kết quả qua schema, ghi lộ trình độ khó và biểu thị đúng kỹ năng bỏ dở. |
| M6.3 | Bắt buộc | Tích hợp luồng placement trên Web, lưu và hiển thị kết quả. Kiểm giới hạn, tiến trình và các hồ sơ tham chiếu. |

### M7 — Bộ nhớ và kế hoạch học

**Deliverable.** Người học xem, sửa, xóa điểm yếu, nhận đề xuất và xác nhận kế hoạch tuần. **Nghiệm thu.** Đạt [UC-05 tiêu chí 1–5](requirements.md#uc-05--kế-hoạch-học-và-bộ-nhớ-điểm-yếu) và tối thiểu năm ca. 100% mục mới dẫn đến bài làm có thật. Ít nhất 70% hoạt động nhắm vào ba điểm yếu active ưu tiên. Xóa mục, mở lại phiên và thử từ chối kế hoạch mới.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M7.1 | Ưu tiên sớm | Chốt cách gộp điểm yếu, trạng thái, thời hạn lưu và xóa. Chuẩn bị ít nhất năm tài khoản giả lập có lịch sử để kiểm phạm vi và vòng đời dữ liệu. |
| M7.2 | Bắt buộc | Ghi evidence theo mã lượt làm và gộp lỗi lặp. Kiểm truy cập theo chủ sở hữu và mục đã xóa không xuất hiện lại ở phiên sau, context đã nén hoặc checkpoint cũ. |
| M7.3 | Bắt buộc | Sinh và kiểm kế hoạch theo ngày thi, số giờ và điểm yếu. Thực hiện xác nhận/từ chối trên Web, giữ kế hoạch đang áp dụng khi bị từ chối và chạy bộ eval. |

### M8 — Hội đồng giám khảo Writing

**Deliverable.** Web hiển thị hai bản chấm độc lập và kết quả moderator, chuyển ca thiếu căn cứ vào hàng duyệt từ M2. **Nghiệm thu.** Đạt [UC-06 tiêu chí 1–5](requirements.md#uc-06--hội-đồng-giám-khảo) và tối thiểu năm ca. Trace chứng minh hai context độc lập. Moderator chạy đúng ngưỡng 100% ca. So trên cùng benchmark với M4, MAE không cao hơn chấm đơn và có bảng chi phí, độ trễ.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M8.1 | Ưu tiên sớm | Chốt contract bản chấm độc lập, kết quả moderator và trạng thái chuyển vào hàng duyệt M2. Kiểm mỗi giám khảo chỉ đọc dữ liệu được giao. |
| M8.2 | Bắt buộc | Điều phối hai lượt chấm, tính độ lệch bằng code, gọi moderator theo ngưỡng và chuyển ca thiếu căn cứ. Kiểm ca đồng thuận, ca đúng biên và ca vượt ngưỡng. |
| M8.3 | Bắt buộc | Hiển thị điểm được phép công bố, lý do và vị trí dẫn chứng trên Web. Chạy eval và so cùng tập với chấm đơn M4 theo cấu hình có thể tái lập. |

### M9 — Hoàn thiện báo cáo và giáo viên duyệt

**Deliverable.** Mở rộng luồng M2 thành hàng đợi duyệt Writing/Speaking và báo cáo tuần đa kỹ năng theo người học/lớp. **Nghiệm thu.** Đạt [UC-07 tiêu chí 1–5](requirements.md#uc-07--báo-cáo-tiến-bộ-và-duyệt-điểm) và tối thiểu năm ca. Đối chiếu số liệu với kho, kiểm 100% điểm có nhãn nguồn, thử phiên chờ qua khởi động lại và chặn 100% truy cập vượt quyền trong eval. Audit ghi thao tác và thay đổi.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M9.1 | Ưu tiên sớm | Hoàn thiện quy tắc cần duyệt cho Writing/Speaking và ca moderator chuyển sang. Kiểm phạm vi giáo viên và quyền công bố trên nhiều lớp giả lập. |
| M9.2 | Bắt buộc | Mở rộng hàng đợi và checkpoint M2 để xử lý Writing/Speaking. Thử duyệt, sửa, từ chối, thao tác lặp và mở lại phiên. Điểm cần duyệt chỉ xuất hiện sau quyết định hợp lệ. |
| M9.3 | Bắt buộc | Mở rộng báo cáo tuần với diễn biến band theo kỹ năng, điểm yếu, mức hoàn thành kế hoạch và đề xuất. Kiểm số liệu, nhãn và quyền đọc. Hoàn thiện audit, kiểm tuần chưa có dữ liệu và chạy eval với các ca sai lớp/sai chủ sở hữu. |

### M10 — Nghiệm thu và bàn giao Web

**Deliverable.** Ứng dụng Web chạy trên môi trường đích, có hướng dẫn tái lập và gói minh chứng đồ án. **Nghiệm thu.** Luồng người học/giáo viên của cả bảy UC chạy trên trình duyệt. Một lệnh chạy được toàn bộ eval, xuất kết quả có cấu trúc và báo các chỉ số yêu cầu. Có ít nhất hai mốc regression, ít nhất năm ca an toàn, hai skill dùng lại được, tối thiểu một công cụ ngoài thật và một trace thành công với dữ liệu giả lập cho mỗi UC.

| Task | Ưu tiên | Đầu ra và điều kiện nghiệm thu |
| --- | --- | --- |
| M10.1 | Bắt buộc | Rà bộ eval, hai skill từ M3/M4 và trace chung. Chạy toàn bộ eval trên bản tích hợp đầu và bản sau cải tiến, đối chiếu cấu hình, báo hồi quy và chạy lại sau sửa. Kiểm lại bốn tiêu chí demo M3 trên bản bàn giao. |
| M10.2 | Bắt buộc | Chuẩn bị triển khai Web, cấu hình secret và dữ liệu, hướng dẫn chạy từ checkout sạch. Smoke test trên môi trường đích bằng tài khoản giả lập, kiểm lỗi phụ thuộc và cách phục hồi. |
| M10.3 | Bắt buộc | Hoàn thiện báo cáo kỹ thuật, bảng phân công, nguồn và giấy phép, trace mẫu, số đo, chính sách dữ liệu, minh bạch AI và video demo tối đa 15 phút. Đối chiếu danh mục nộp trong yêu cầu. |

## Rủi ro và điều kiện để tiếp tục

| Điểm cần xử lý | Ảnh hưởng | Điều kiện để tiếp tục |
| --- | --- | --- |
| Thiếu nguồn có quyền dùng, người chấm hoặc nhãn tham chiếu | Chặn nghiệm thu UC-04 ở M3 hoặc benchmark các mốc sau. | Khởi động M3.1, M4.1 và M5.1 sớm. Chốt người kiểm/chấm hoặc nguồn nhãn hợp lệ, tách dữ liệu hiệu chỉnh khỏi dữ liệu dùng để báo cáo. |
| Rubric Writing cần giữ đúng điều kiện giới hạn band, Web cần quyền sử dụng nội dung rubric | Ảnh hưởng kết quả chấm và cách hiển thị trích dẫn. | Đối chiếu bản trích với PDF, ghi quyền sử dụng và phạm vi hiển thị trước khi bàn giao. [Nguồn dữ liệu](data_sources.md) |
| Hai chỗ cần đối chiếu với giảng viên về Listening và ngân sách sửa output Writing | Có thể thay đổi bộ ca nghiệm thu và hợp đồng chấm. | Ghi kết luận cùng căn cứ ở mục [các điểm cần chốt](requirements.md#các-điểm-cần-chốt-trước-thiết-kế-chi-tiết) trước khi nghiệm thu các phần liên quan. |
| Thiếu quyết định nghiệp vụ theo từng UC | Ảnh hưởng các ngưỡng, điều kiện dừng, thời hạn lưu và chuyển giáo viên duyệt. | Chốt với người phụ trách tại bước thiết kế chi tiết của UC liên quan, sau đó cập nhật tiêu chí kiểm thử. |
| Checkpoint và trạng thái công bố không nhất quán sau khi khởi động lại | Có thể mất phiên, ghi lặp hoặc hiển thị điểm chưa duyệt. | Kiểm việc dừng, tiếp tục, thao tác lặp và ranh giới quyền ngay trong M2. Chạy lại ca khi mở rộng duyệt ở M8–M9. |
| Mất dữ liệu khi khôi phục checkpoint hoặc giữ dữ liệu đã xóa | Có thể tiếp tục sai lượt làm, mất căn cứ hoặc đưa dữ liệu cũ vào lần gọi model. | M2 kiểm mã lượt và dẫn chứng sau khi khôi phục checkpoint. M7 kiểm việc xóa trên dữ liệu dẫn xuất và context nén. |
| Phạm vi demo được chấm theo tiêu chí hoàn tất toàn bộ UC | UC-02 và UC-07 mới demo một phần ở M3. | Xác nhận cách tính với giảng viên trước khi dùng M3 làm mốc nghiệm thu chính thức. Nếu cần đủ toàn bộ ba UC, M4 và M9 là các mốc hoàn tất tương ứng cho Writing và báo cáo/duyệt. |
| Quota, chi phí hoặc độ trễ model | Ảnh hưởng demo và các lượt eval dùng model thật. | Ghi số lượt gọi, độ trễ, token và chi phí theo run. Dùng phản hồi giả lập cho kiểm thử xác định được, dành ngân sách model thật cho eval chất lượng và smoke test. |
| Kiểm thử hồi quy hiện có chỉ nằm cục bộ | Checkout sạch cần cách riêng để tái lập test tích hợp Web. | M1.4 đưa test Web mới và fixture giả lập vào Git, ghi lệnh chạy từ checkout sạch. Chạy bộ hồi quy hiện có trên máy phát triển. |

## Cách theo dõi và đóng mốc

Trước khi bắt đầu một mốc, chuyển task đầu tiên sang **Thiết kế chi tiết** và ghi contract, luồng lỗi, quyết định còn mở và ca kiểm thử. Sau khi chốt thiết kế, chuyển qua **Triển khai → Kiểm thử/Review → Hoàn thành**. Task đang chờ phụ thuộc ghi **Bị chặn** cùng mã phụ thuộc và điều kiện để tiếp tục. Các task chưa bắt đầu có trạng thái **Chờ làm**.

**DoD cho mỗi task.** Đạt điều kiện nghiệm thu trong backlog, có kết quả test hoặc bằng chứng review tương ứng, đã thử giao diện với thành phần phụ thuộc, không còn lỗi nghiêm trọng đã biết. Cập nhật tài liệu liên quan nếu hành vi thay đổi. Ca demo và bằng chứng review dùng dữ liệu giả lập hoặc dữ liệu chuẩn có quyền sử dụng, tránh ghi bí mật và dữ liệu người học thật vào Git.

**DoD cho mỗi milestone.** Tất cả task bắt buộc đạt DoD, demo được luồng đầu-cuối, chạy hồi quy các luồng chịu ảnh hưởng và lưu bằng chứng theo tiêu chí của mốc. Đóng M3 sau khi đạt cả bốn tiêu chí demo. Ghi UC đã đạt nghiệm thu đầy đủ theo mốc dành cho UC đó. Đóng M10 sau khi có smoke test môi trường đích và bộ minh chứng nộp theo [yêu cầu chung](requirements.md#yêu-cầu-chung-và-cách-kiểm-chứng). Giữ thời gian riêng cho tích hợp, kiểm thử, sửa lỗi và tài liệu.
