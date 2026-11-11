# QUY TRÌNH PHÁT TRIỂN PHẦN MỀM 7 BƯỚC

**Phương pháp:** Documentation-driven + Iterative Development  
**Phạm vi áp dụng:** Dự án cá nhân, nhóm nhỏ; đặc biệt phù hợp với hệ thống có API, database, pipeline dữ liệu hoặc AI.  
**Nguyên tắc:** Hiểu yêu cầu trước khi code; thiết kế tổng thể trước, thiết kế chi tiết theo từng mốc; kiểm thử và cập nhật tài liệu liên tục.

## Tổng quan luồng thực hiện

1. **Requirements Analysis** → xác định bài toán, phạm vi và tiêu chí chấp nhận.
2. **High-level Design** → thiết kế kiến trúc tổng thể và ranh giới module.
3. **Planning & Milestones** → chia mốc, ưu tiên và phụ thuộc.
4. **Detailed Design** → thiết kế chi tiết phần sắp triển khai.
5. **Implementation** → lập trình theo task nhỏ, tích hợp dần.
6. **Testing & Review** → kiểm thử, đối chiếu yêu cầu, phản hồi và sửa.
7. **Deployment & Maintenance** → triển khai, theo dõi và cải tiến.

**Cách lặp:** Thực hiện bước 1–3 ở mức toàn dự án; lặp bước 4–6 cho **từng milestone**. Khi có thay đổi quan trọng, quay lại cập nhật bước 1–3. Bước 7 có thể diễn ra sau mỗi bản phát hành nhỏ, không nhất thiết đợi toàn bộ dự án hoàn tất.

---

## 1. Requirements Analysis — Phân tích yêu cầu

**Mục tiêu:** Hiểu *vì sao* xây hệ thống và *hệ thống cần làm gì*, chưa quyết định quá sớm về công nghệ.

**Công việc:**
1. Xác định người dùng, vấn đề, mục tiêu và kết quả mong muốn.
2. Liệt kê chức năng/use case; mô tả đầu vào, đầu ra và luồng chính của mỗi use case.
3. Xác định yêu cầu phi chức năng cần thiết: bảo mật, hiệu năng, độ tin cậy, chi phí, khả năng vận hành.
4. Xác định phạm vi **in-scope/out-of-scope**, giả định, ràng buộc và nguồn dữ liệu.
5. Viết **acceptance criteria** có thể kiểm chứng; phân biệt yêu cầu bắt buộc và tùy chọn.
6. Kiểm tra các điểm mơ hồ với người giao việc hoặc nhóm; không để AI tự suy đoán thành yêu cầu chính thức.

**Đầu ra:** `docs/requirements.md` (nhóm **Requirements**), danh sách use case và acceptance criteria.

**Điều kiện qua bước:** Các yêu cầu ưu tiên cao đủ rõ để kiểm thử; phạm vi và điểm chưa chắc chắn được ghi nhận.


## 2. High-level Design — Thiết kế tổng thể

**Mục tiêu:** Biết các thành phần chính, trách nhiệm và cách trao đổi dữ liệu; chưa cần mô tả mọi hàm.

**Công việc:**
1. Phác sơ đồ kiến trúc: UI/API, service, database, các tích hợp ngoài.
2. Chia module theo trách nhiệm; định nghĩa ranh giới và giao diện giữa các module.
3. Vẽ **end-to-end flow**: yêu cầu đi qua những thành phần nào, kết quả trở về ra sao.
4. Phác **data flow/pipeline**, dữ liệu đầu vào/đầu ra và vị trí lưu trữ.
5. Chọn công nghệ có lý do: độ phức tạp, khả năng của nhóm, chi phí, khả năng bảo trì.
6. Xác định rủi ro lớn và làm **proof of concept/spike** ngắn nếu một lựa chọn còn nhiều bất định.
7. Ghi các quyết định và phương án bị loại, để dễ xem lại khi cần.

**Đầu ra:** `docs/design/architecture.md`, sơ đồ hệ thống, danh sách module và các quyết định thiết kế quan trọng (nhóm **Design Docs**).

**Điều kiện qua bước:** Mỗi module có trách nhiệm rõ; luồng chính đi xuyên hệ thống có thể giải thích được; rủi ro lớn có hướng xử lý.

**Lưu ý:** Database schema và pipeline ở bước này chỉ ở **mức tổng quan**. Chi tiết bảng, trường, API payload, thuật toán thuộc bước 4.

## 3. Planning & Milestones — Lập kế hoạch và chia mốc

**Mục tiêu:** Biến kiến trúc thành kế hoạch có thể thực hiện và kiểm soát tiến độ.

**Công việc:**
1. Chia dự án thành các **milestone tạo ra kết quả kiểm chứng được** (ưu tiên luồng end-to-end nhỏ hoạt động sớm).
2. Xác định phụ thuộc giữa các mốc; chọn thứ tự tránh tắc nghẽn tích hợp.
3. Phân rã mỗi mốc thành task nhỏ; ghi owner, độ ưu tiên, ước lượng nếu cần.
4. Ghi rõ **deliverable**, **acceptance criteria** và **Definition of Done (DoD)** cho từng mốc/task.
5. Dành thời gian cho test, tích hợp, sửa lỗi và cập nhật tài liệu, không chỉ tính thời gian code.
6. Theo dõi backlog, rủi ro, blockers; điều chỉnh kế hoạch khi phát hiện thông tin mới.

**Đầu ra:** `docs/plan.md`, task backlog/board, danh sách milestone và tiêu chí hoàn thành.

**Điều kiện qua bước:** Mốc đầu tiên có đầu ra đo được, các task quan trọng có thứ tự và người phụ trách.

**Ví dụ mốc:** “Kho đề có thể thêm/đọc đề qua API và vượt qua test tích hợp” tốt hơn “Làm database”.

## 4. Detailed Design — Thiết kế chi tiết cho milestone hiện tại

**Mục tiêu:** Hiểu rõ *sẽ code như thế nào* trước khi viết code phức tạp; chỉ đi sâu vào phần chuẩn bị thực hiện.

**Công việc:**
1. Chốt input/output, interface/API contract, kiểu dữ liệu, schema và validation.
2. Thiết kế database chi tiết (bảng, quan hệ, constraint, migration) **nếu mốc có database**.
3. Mô tả pipeline theo từng bước, xử lý lỗi, retry/timeout và trường hợp biên **nếu có**.
4. Vẽ sequence diagram/flowchart cho luồng khó; viết **mã giả** cho thuật toán hoặc logic không hiển nhiên.
5. Định nghĩa test cases: happy path, invalid input, lỗi phụ thuộc, edge cases.
6. Đối chiếu thiết kế với yêu cầu và kiến trúc tổng thể; cập nhật quyết định khi cần.

**Đầu ra:** `docs/design/<module>.md`, schema/API contract, pseudocode và test cases (nhóm **Design Docs**).

**Điều kiện qua bước:** Có thể giải thích rõ cách module hoạt động và cách chứng minh nó đúng. Không cần mã giả cho CRUD hoặc logic quá đơn giản.

## 5. Implementation — Lập trình và tích hợp

**Mục tiêu:** Hiện thực thiết kế thành phần mềm chạy được, thay vì viết một lần toàn bộ hệ thống.

**Công việc:**
1. Tạo branch/task; cấu hình môi trường và quản lý secret qua biến môi trường, không commit API key.
2. Code từng phần nhỏ theo interface và acceptance criteria; ưu tiên đường đi chính hoạt động trước.
3. Viết test phù hợp trong quá trình code, không đợi đến cuối mốc.
4. Chạy formatter/linter/type checker nếu dự án dùng; commit nhỏ, mô tả rõ.
5. Tích hợp với module liên quan sớm; dùng mock/stub có kiểm soát khi phụ thuộc chưa sẵn sàng.
6. Ghi lại các khác biệt so với thiết kế, giới hạn và quyết định thực tế.

**Đầu ra:** Source code, tests, commit/PR và `docs/implementation/<module>.md` khi cần (nhóm **Implementation Notes**).

**Điều kiện qua bước:** Code chạy được ở môi trường phát triển, có test cơ bản và có thể review; chưa được coi là xong milestone nếu chưa qua bước 6.

## 6. Testing & Review — Kiểm thử, đối chiếu và điều chỉnh

**Mục tiêu:** Chứng minh phần mềm **đúng yêu cầu**, không chỉ “chạy không lỗi”.

**Công việc:**
1. Chạy **unit tests** cho logic đơn lẻ và **integration tests** cho tương tác giữa module.
2. Chạy **end-to-end/acceptance tests** cho các luồng quan trọng; kiểm tra input sai, lỗi mạng, dữ liệu thiếu.
3. Kiểm tra bảo mật và hiệu năng ở mức tương xứng với rủi ro dự án.
4. Review code: tính đúng, dễ hiểu, trùng lặp, xử lý lỗi, logging, secrets.
5. Demo kết quả cho nhóm/người giao việc; đối chiếu từng acceptance criterion.
6. Ghi bug, sửa và chạy lại test liên quan; cập nhật tài liệu nếu triển khai thay đổi.
7. Đánh giá DoD; chỉ đóng task/milestone khi đáp ứng tiêu chí. Nếu không, quay lại bước 4 hoặc 5; nếu sai phạm vi/kiến trúc, quay lại bước 1–3.

**Đầu ra:** Test results, bug list, review notes, milestone được chấp nhận hoặc danh sách việc cần sửa.

**Điều kiện qua bước:** Acceptance criteria đạt, lỗi nghiêm trọng được xử lý, DoD đạt; vấn đề còn tồn đọng được ghi nhận và chấp thuận rõ ràng.

## 7. Deployment & Maintenance — Triển khai và bảo trì

**Mục tiêu:** Đưa phần mềm vào môi trường sử dụng, quan sát hành vi thực tế và cải tiến an toàn.

**Công việc:**
1. Chuẩn bị cấu hình môi trường, secrets, database migration, CI/CD nếu cần.
2. Triển khai staging/demo trước production khi phù hợp; chạy smoke test sau deploy.
3. Thiết lập logging, theo dõi lỗi, health check và cảnh báo theo quy mô.
4. Có phương án backup/rollback với các thay đổi có rủi ro.
5. Thu thập feedback, bug report và nhu cầu mới; ưu tiên vào backlog.
6. Cập nhật tài liệu vận hành và **Implementation Notes**; mở chu kỳ mới từ bước thích hợp.

**Đầu ra:** Bản phát hành có thể sử dụng, deployment guide/runbook, backlog cải tiến.

**Điều kiện hoàn thành bản phát hành:** Triển khai thành công, luồng chính chạy được trên môi trường đích, có cách xử lý sự cố cơ bản.

---

## Ba loại tài liệu cần phân biệt

| Loại | Trả lời câu hỏi | Tạo/cập nhật khi nào | Ví dụ |
|---|---|---|---|
| **Requirements** | **Phải làm gì?** | Bước 1; sửa khi phạm vi/yêu cầu thay đổi | Use case, acceptance criteria, ràng buộc |
| **Design Docs** | **Dự định làm như thế nào?** | Bước 2 và 4; sửa khi thay đổi thiết kế | Architecture, database schema, API contract, pipeline, pseudocode |
| **Implementation Notes** | **Thực tế đã làm như thế nào?** | Trong bước 5–7 | Lệnh chạy, migration thực tế, cấu hình, khác biệt so với thiết kế, hạn chế |

**Quy tắc:** Không bắt buộc mỗi ý tưởng phải có một file riêng; chỉ tách file khi giúp dễ tìm và bảo trì. Design Docs không phải “bản đúng vĩnh viễn”: nếu code thay đổi có chủ đích, cần cập nhật thiết kế hoặc ghi rõ lý do khác biệt. Requirements không được tự ý sửa để hợp thức hóa code đã viết.

### Cấu trúc thư mục gợi ý (tối giản)

```text
docs/
├── requirements.md
├── plan.md
├── design/
│   ├── architecture.md
│   └── <module>.md
├── implementation/
│   └── <module>.md
└── deployment.md
```

Chỉ tạo file khi thực sự có nội dung cần quản lý; dự án nhỏ có thể gộp tài liệu.

## Definition of Done (DoD) — Áp dụng ở từng task/milestone

**DoD** là tiêu chuẩn chung để một công việc được đánh dấu **Done**, khác với **acceptance criteria** (điều kiện đúng của *một chức năng cụ thể*).

### Checklist DoD mặc định cho task code

- [ ] Chức năng đáp ứng acceptance criteria của task.
- [ ] Test liên quan chạy đạt; có test cho trường hợp quan trọng và lỗi dễ gặp.
- [ ] Không còn lỗi nghiêm trọng đã biết; lỗi còn lại được ghi rõ và chấp nhận.
- [ ] Code được tự review hoặc peer review; không để lộ secrets.
- [ ] Đã tích hợp/kiểm thử giao diện với module phụ thuộc, **nếu áp dụng**.
- [ ] Requirements/Design Docs/Implementation Notes liên quan được cập nhật **nếu có thay đổi**.
- [ ] Có thể chạy lại hoặc demo kết quả theo hướng dẫn rõ ràng.

**DoD milestone:** Tất cả task bắt buộc đạt DoD, luồng end-to-end của mốc chạy đạt, các acceptance criteria của mốc được xác nhận. **DoD release:** Thêm smoke test môi trường đích, kế hoạch xử lý sự cố và hướng dẫn triển khai phù hợp.

### Mẫu task

```md
### TASK-012 — API lấy đề Writing
- Mục tiêu: Lấy đề theo item_id.
- Phụ thuộc: Schema ngân hàng đề.
- Acceptance criteria:
  - ID hợp lệ → trả về đề đúng cấu trúc.
  - ID không tồn tại → trả về lỗi phù hợp.
- Test: happy path, ID không tồn tại, dữ liệu lỗi.
- DoD: Áp dụng checklist chung.
- Trạng thái: Todo / In progress / Review / Done.
```

## Quy tắc sử dụng AI hỗ trợ lập trình

AI là **trợ lý đề xuất và kiểm tra**, không phải nguồn xác thực cuối cùng cho yêu cầu hoặc quyết định kiến trúc.

1. **Ở bước 1:** Cho AI tóm tắt yêu cầu, phát hiện mâu thuẫn và liệt kê câu hỏi còn thiếu; **không cho tự thêm yêu cầu** ngoài phạm vi đã duyệt.
2. **Ở bước 2:** Yêu cầu 2–3 phương án kiến trúc khi thực sự có lựa chọn, nêu trade-off về độ phức tạp, chi phí, độ tin cậy và khả năng bảo trì; người phát triển chốt quyết định.
3. **Ở bước 3:** Nhờ AI chia milestone/task, chỉ ra phụ thuộc và rủi ro; tự kiểm tra tính khả thi của ước lượng.
4. **Ở bước 4:** Yêu cầu AI giải thích input/output, luồng dữ liệu, schema, mã giả và edge cases **trước khi code**. Kiểm chứng API/library theo tài liệu chính thức khi có thể.
5. **Ở bước 5:** Cho AI code theo **một task rõ ràng**, kèm tiêu chí chấp nhận; yêu cầu giải thích những quyết định không hiển nhiên. Không paste bí mật, dữ liệu nhạy cảm hoặc thông tin chưa được phép chia sẻ vào AI.
6. **Ở bước 6:** Nhờ AI gợi ý test, review logic và phân tích bug; **phải tự chạy test và kiểm tra kết quả thực tế**. Không coi “AI nói đã test” là bằng chứng.
7. **Ở bước 7:** AI có thể hỗ trợ viết hướng dẫn deploy, checklist và phân tích log đã được loại bỏ thông tin nhạy cảm; người phụ trách xác nhận trước thay đổi production.

**Prompt mẫu ngắn:**

> Đây là requirements, thiết kế hiện tại và task cần làm. Hãy (1) nhắc lại mục tiêu và giả định, (2) chỉ ra thông tin còn thiếu, (3) giải thích flow và đề xuất thiết kế đơn giản nhất đáp ứng yêu cầu, (4) viết mã giả nếu logic phức tạp, (5) đề xuất test cases. Chưa viết code cho đến khi thiết kế được duyệt. Không tự thêm chức năng ngoài phạm vi.

**Trước khi dùng code AI sinh:** Hiểu code, đọc diff, kiểm tra dependency/version, chạy test, kiểm tra secrets, đánh giá rủi ro; nếu không giải thích được code hoạt động ra sao thì chưa nên merge.

## Cách vận hành mỗi milestone (mẫu thực tế)

1. **Chọn mốc:** Lấy task ưu tiên từ backlog; xác nhận đầu ra và acceptance criteria.
2. **Thiết kế vừa đủ:** Chốt contract/schema/flow/mã giả của mốc; không thiết kế chi tiết phần chưa làm.
3. **Code từng task:** Commit nhỏ, tích hợp sớm, viết test trong quá trình code.
4. **Review & test:** Chạy test, demo luồng mốc, đối chiếu acceptance criteria và DoD.
5. **Quyết định:** Đạt → đóng mốc, cân nhắc phát hành; chưa đạt → sửa và kiểm thử lại.
6. **Đồng bộ tài liệu:** Cập nhật ba nhóm tài liệu liên quan, kế hoạch và backlog trước mốc tiếp theo.

### Ví dụ rút gọn: hệ thống chấm IELTS Writing

- **Toàn dự án (1–3):** Xác định use case chấm bài, kiến trúc API + bộ chấm + kho dữ liệu + giao diện; chia mốc theo phụ thuộc.
- **Mốc A — Kho đề:** Thiết kế schema/API → code CRUD cần thiết → test dữ liệu và API → DoD.
- **Mốc B — Chấm bài:** Thiết kế input/output schema, pipeline gọi model và xử lý lỗi → code → test validation, lỗi API và kết quả mẫu → DoD.
- **Mốc C — Tích hợp:** Kết nối kho đề và bộ chấm → test end-to-end, kiểm tra lỗi và hiệu năng cơ bản → DoD.
- **Phát hành:** Deploy bản demo, smoke test, thu feedback và lập backlog tiếp theo.

## Những sai lầm cần tránh

- Viết toàn bộ database schema, pipeline và mã giả trước khi xác minh yêu cầu.
- Đánh đồng “đã code” với “đã hoàn thành”.
- Chia milestone theo tên công nghệ thay vì đầu ra có thể kiểm chứng.
- Viết quá nhiều tài liệu nhưng không cập nhật khi code thay đổi.
- Chỉ kiểm thử vào cuối dự án; tích hợp các module quá muộn.
- Tin kết quả, thư viện hoặc nhận định của AI mà không xác minh.
- Bắt mọi task phải có sơ đồ và mã giả, kể cả logic rất đơn giản.

## Tóm tắt một dòng

**Yêu cầu → Kiến trúc tổng thể → Kế hoạch → [Thiết kế chi tiết → Code → Test/Review] lặp theo milestone → Deploy/Monitor → Feedback → Cập nhật yêu cầu, thiết kế và kế hoạch khi cần.**
