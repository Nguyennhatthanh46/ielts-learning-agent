# Thiết kế chi tiết M2 duyệt Writing trên Web

M2 nối [luồng chấm M1](../implementation/m1_writing_web.md) với phần duyệt và báo cáo tuần Writing của [UC-07](../requirements.md#uc-07--báo-cáo-tiến-bộ-và-duyệt-điểm). Mọi bài Writing nộp qua Web đều cần giáo viên đúng lớp duyệt. Demo dùng tài khoản giả lập có sẵn ở hai lớp và một thao tác **Approve**. Sửa điểm, từ chối và báo cáo đa kỹ năng nằm ở M9. [Kế hoạch M2](../plan.md#m2--writing-có-giáo-viên-duyệt)

## Phần tái sử dụng từ M1

- FastAPI giữ luồng JSON Lines và các sự kiện tiến trình hiện có. Sự kiện cuối của lượt chấm Web chuyển từ `result` sang `pending_review` sau khi lưu được checkpoint. Sự kiện này chỉ chứa mã lượt làm và trạng thái.
- `assess_submission` tiếp tục trả kết quả đã kiểm và context Chroma. Trích nguồn từ context đó và lưu chung với bản chấm. React dùng lại `AssessmentResult` cho giáo viên xem bản chấm và người học xem bài đã công bố. CLI giữ luồng demo hiện tại.
- M2 chạy cục bộ với một tiến trình FastAPI. Thêm LangGraph và `langgraph-checkpoint-sqlite` vào backend khi triển khai. React dùng chung trang hiện tại, thêm đăng nhập, lịch sử/báo cáo cho người học và hàng chờ cho giáo viên. [LangGraph Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers)

## Phiên, quyền và dữ liệu

Dùng một người học và một giáo viên giả lập cho mỗi lớp. Backend khởi tạo các tài khoản theo cấu hình demo cục bộ, lưu mật khẩu dưới dạng băm có salt. Khi đăng nhập thành công, backend cấp token ngẫu nhiên trong cookie `HttpOnly`, `SameSite=Lax`; SQLite giữ bản băm của token. Đăng xuất hủy phiên. Tầng API tra vai trò và lớp từ phiên đã xác thực. Các yêu cầu ghi từ trình duyệt kiểm cùng origin của Web.

Chủ dự án chọn cấu hình mật khẩu bốn tài khoản giả lập qua `.env` cục bộ. Tên đăng nhập là `learner_a`, `teacher_a`, `learner_b` và `teacher_b`. Máy chủ dùng mật khẩu trong cấu hình khi khởi tạo tài khoản lần đầu.

| Người dùng | Quyền trong M2 |
| --- | --- |
| Người học | Nộp bài, xem trạng thái lượt của mình, xem và xuất kết quả của mình sau khi công bố, xem báo cáo tuần của mình. |
| Giáo viên | Xem hàng chờ và bản chấm thuộc lớp được giao, duyệt bài trong lớp. |

Dùng SQLite nghiệp vụ tại `.local/m2.sqlite3` và file `.local/m2_checkpoints.sqlite3` cho `SqliteSaver`. Khởi tạo bảng nghiệp vụ và dữ liệu demo khi chạy lần đầu, giữ nguyên dữ liệu ở lần chạy sau. Bật khóa ngoại cho kết nối nghiệp vụ. Lưu thời gian theo UTC. `class_id` là mã lớp trong fixture. Tại lúc nộp, chép mã lớp của người học vào lượt làm để xác định phạm vi duyệt.

| Bảng | Trường cần thiết và ràng buộc |
| --- | --- |
| `users` | `id` PK, `username` UNIQUE, `password_hash`, `role` thuộc `learner/teacher`, `class_id`. |
| `sessions` | `token_hash` PK, `user_id` FK, `expires_at`. Xóa phiên khi đăng xuất. |
| `writing_attempts` | `id` UUID PK, `learner_id` FK, `class_id`, `item_id`, `essay_text`, `submitted_at`, `status` thuộc `scoring/pending_review/published/failed`. `result_json` chứa `WritingAssessment` và `rubric_sources` sau khi chấm hợp lệ. `approved_by` FK, `approved_at` và `published_at` trống lúc nộp. Chỉ công bố khi có bản chấm và quyết định duyệt. |
| `writing_audit` | `id` PK, `attempt_id` FK, `actor_id` FK, `action` thuộc `approved/published`, `occurred_at`. Mỗi hành động ghi một lần cho mỗi lượt làm. |

Khóa truy cập nghiệp vụ là `attempt_id`. M2 dùng cùng UUID làm `thread_id` của LangGraph và `run_id` trong trace. Checkpoint chỉ cần mã lượt làm và dữ liệu ngắn của bước đang chạy. Bài gốc, kết quả đã kiểm, trích dẫn và quyết định lấy từ SQLite nghiệp vụ.

## Workflow chấm và duyệt

```mermaid
flowchart LR
    S["Nộp bài"] --> A["Chấm bằng lõi M1"]
    A --> W["Lưu bản chấm và dừng chờ duyệt"]
    W -->|"Giáo viên đúng lớp duyệt"| P["Công bố điểm và ghi audit"]
    P --> R["Kết quả và báo cáo tuần"]
    A -->|"Chấm thất bại"| F["Đánh dấu lỗi"]
```

1. **Nộp.** Xác thực người học, kiểm đề và bài như M1 rồi ghi lượt ở trạng thái `scoring`. Graph chạy chấm trong worker hiện có và gửi tiến trình an toàn. Lưu kết quả đã kiểm, sau đó node duyệt gọi `interrupt()`. Sau khi graph trả về trạng thái dừng đã lưu, đổi lượt sang `pending_review` và gửi sự kiện cuối.
2. **Duyệt.** API kiểm vai trò và lớp, đọc checkpoint theo `thread_id` của lượt làm. Ghi người duyệt, thời điểm và audit trong một giao dịch. Sau đó gọi `Command(resume=True)` với cùng `thread_id`. Node chờ duyệt chỉ nhận quyết định và kiểm bản ghi đã lưu. LangGraph chạy lại từ đầu node bị ngắt khi tiếp tục, nên phần này không gọi lại bộ chấm hoặc ghi thêm audit. [LangGraph Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
3. **Công bố.** Graph cập nhật `published`, `published_at` và audit trong một giao dịch có điều kiện theo lượt làm. Người học chỉ đọc điểm từ hàng `published`.

Một khóa trong tiến trình tuần tự hóa yêu cầu duyệt của demo. Kiểm quyền trước khi trả kết quả cho cả lần đầu và lần gửi lặp. Nếu đã công bố, trả trạng thái hiện tại. Nếu đã ghi duyệt nhưng lần tiếp tục bị gián đoạn, yêu cầu duyệt lại dùng quyết định đầu tiên. Nếu checkpoint còn dừng, gửi `Command(resume=True)`. Nếu đã qua bước dừng và còn việc, dùng `invoke(None, config)` để tiếp tục checkpoint mới nhất. Chỉ lần chuyển trạng thái thành công được ghi audit công bố. [Tiếp tục một thread đã lưu](https://docs.langchain.com/oss/python/langgraph/checkpointers#choose-how-to-continue-a-thread)

Khi worker bị ngắt hoặc máy chủ khởi động lại, đối chiếu lượt còn `scoring` với checkpoint. Lượt có bản chấm hợp lệ và checkpoint chờ duyệt được đưa vào hàng chờ. Lượt chấm bị gián đoạn trước điểm dừng chuyển sang `failed` để người học gửi lại thủ công. Nếu checkpoint của bài chờ bị thiếu, báo lỗi và giữ kín kết quả. Kiểm riêng ca mất kết nối sau khi đã lưu checkpoint để bài vẫn tìm được trong lịch sử.

## Báo cáo tuần

Backend đọc các bài đã công bố của **cùng người học** từ SQLite khi mở báo cáo. Chốt tuần theo ngày duyệt, từ thứ Hai đến trước thứ Hai kế tiếp theo giờ Việt Nam. Tính số bài, band trung bình và danh sách điểm từ cùng tập dữ liệu. Tuần trống trả số bài bằng 0 và band trung bình bằng `null`. Mỗi điểm có nhãn **Teacher reviewed** và liên kết đến kết quả chi tiết.

## Hợp đồng Web

Giữ API đề của M1. Dùng JSON lỗi dạng `{error: {code, message}}` như hiện tại. Trả 401 khi thông tin đăng nhập hoặc phiên không hợp lệ, 403 khi sai vai trò, 404 khi bài không thuộc phạm vi, 409 khi bài chưa sẵn sàng để duyệt, và 503 nếu phần lưu trữ hoặc checkpoint không sẵn sàng. Lỗi chấm sau khi mở stream giữ sự kiện `error` của M1. Phản hồi riêng theo phiên dùng `Cache-Control: no-store`.

| Endpoint | Đầu vào và đầu ra |
| --- | --- |
| `POST /api/session` | `{username, password}` → cookie và `{id, username, role}`. |
| `GET /api/session`, `DELETE /api/session` | Đọc danh tính hiện tại hoặc hủy phiên. |
| `POST /api/writing/assessments` | Body M1, yêu cầu phiên người học. Tiến trình M1 → `{type:"pending_review", attempt_id, status:"pending_review"}` hoặc `error`. |
| `GET /api/writing/attempts` | Người học nhận các lượt của mình. Giáo viên nhận bài chờ thuộc lớp. Mỗi mục có `attempt_id`, `item_id`, `status`, `submitted_at`. |
| `GET /api/writing/attempts/{attempt_id}` | Trả thông tin lượt làm. Thêm `essay_text`, `assessment`, `rubric_sources` khi giáo viên đúng lớp xem bài chờ/đã công bố hoặc người học sở hữu xem bài đã công bố. Người học thấy trạng thái khi bài còn chờ. |
| `POST /api/writing/attempts/{attempt_id}/approve` | Giáo viên đúng lớp, body rỗng. Trả `{attempt_id, status:"published"}` khi hoàn thành. Gửi lại sau công bố trả cùng trạng thái. |
| `GET /api/writing/weekly-report` | Phiên người học. Trả `{week_start, week_end_exclusive, attempt_count, average_band, attempts}`. Mỗi điểm có mã lượt, ngày, band và nhãn nguồn. |

React xuất JSON từ kết quả đã được API cho đọc sau công bố. Dùng lại màn hình kết quả M1 cho bản chấm của giáo viên và bài đã công bố của người học. Tải lại lịch sử hoặc hàng chờ khi mở trang và sau thao tác duyệt. Xóa dữ liệu theo phiên khỏi giao diện khi đăng xuất.

## Kiểm thử để đóng M2

| Ca | Bằng chứng cần có |
| --- | --- |
| Dừng rồi tiếp tục | Nộp bài giả lập, xác nhận có checkpoint, dừng và mở lại máy chủ với cùng hai file SQLite. Giáo viên đúng lớp duyệt, cùng mã lượt và bản chấm được công bố. Bộ chấm chạy một lần. |
| Quyền và dữ liệu chờ | Học viên khác và giáo viên khác lớp không đọc được bài. Người học không duyệt được. Học viên sở hữu bài chỉ nhận trạng thái chờ qua stream, chi tiết, báo cáo và luồng xuất JSON. |
| Duyệt lặp và gián đoạn | Gửi hai yêu cầu duyệt và thử lại sau gián đoạn giữa ghi quyết định và công bố. Chỉ một lần chuyển trạng thái, giữ đúng người duyệt và mỗi hành động audit có một bản ghi. |
| Báo cáo và lỗi | Số bài, band trung bình, nhãn và ranh giới tuần khớp SQLite. Kiểm tuần trống, chấm lỗi và xác minh duyệt bài cùng báo cáo hoạt động khi thiếu khóa Gemini. Bản chấm chưa duyệt vắng mặt trong báo cáo. |
| Hồi quy M1 | Hai Task vẫn hiển thị tiến trình, vị trí dẫn chứng Unicode và liên kết PDF đúng trang sau khi công bố. CLI, test Web và build frontend chạy đạt. |

Đường cơ sở trước M2 gồm 147 test Python (Web và CLI), bốn test frontend và bản build frontend đều đạt. Test API dùng Gemini giả lập và checkpoint SQLite thật trong thư mục tạm. [Kế hoạch M2](../plan.md#m2--writing-có-giáo-viên-duyệt)
