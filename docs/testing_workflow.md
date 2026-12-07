# QUY TRÌNH VIẾT TESTS & CODE (`PER-TASK TDD`)
## DỰ ÁN IELTS LEARNING AGENT — PHẠM VI `P1`

> Áp dụng **Bước 5–7 SDD** ([constitution.md](../constitution.md)) kết hợp `Ponytail Ultra` cho đồ án môn học: **không** viết dồn toàn bộ ~26 tệp test trước khi code; thực thi vòng lặp nhỏ theo từng task trong [tasks.md](../tasks.md).

---

## 1. Phân loại chế độ Test theo nhóm Task

| Nhóm Task | Mã Task (`tasks.md`) | Cách làm | Mục tiêu |
| :--- | :--- | :--- | :--- |
| **Lõi tính toán, Bảo mật & Nghiệp vụ** | `T02`, `T03`, `T04`, `T05`, `T07`, `T10a`, `T10b`, `T11`–`T17` | **Test-First (`Red → Green`)** | Khóa chặt công thức, RBAC, Triggers, `EC-*`, `SEC-01..07` và `Test Contract`; tránh viết test thiên vị theo lỗi của code. |
| **Cấu hình, Client, CLI, Skills, UI & Evals** | `T01`, `T06`, `T08`, `T09`, `T18`–`T20` | **Code + Test gọn song song** | Viết code tối giản rồi chốt đúng các assert trong `DoD`. Frontend chỉ viết 3 tệp test trọng yếu (`textParity`, `components`, `TeacherPage`) kèm `tsc --noEmit` + `vite build`. |

---

## 2. Quy trình 5 bước cho mỗi Task `T_i`

1. **Chốt hợp đồng trước khi code:** Đọc `DoD` của `T_i`, mục `Hợp đồng Kiểm thử (A, B, C)` trong [tasks.md](../tasks.md) và yêu cầu tương ứng ở [spec.md](../spec.md). Nếu còn mơ hồ, hỏi xác nhận trước — không tự suy diễn.
2. **Viết test của riêng `T_i`:** Bám đúng danh sách case trong `DoD` (`valid`, biên `boundary`, và `error_code`). Mọi test offline dùng SQLite `tmp_path` + `FakeLLMClient` (`0` API quota).
3. **Kiểm tra trạng thái `Red` (với nhóm Test-First):** Chạy `pytest <test_file>` xác nhận test fail đúng kỳ vọng trước khi viết logic.
4. **Viết code tối giản (`Green`):** Cài đặt đúng mức tối thiểu để pass `100%` test và đúng `spec.md` (không tạo abstraction, option hay nhánh xử lý không được yêu cầu).
5. **Chạy hồi quy & Đóng task:** Chạy lại test của `T_i` cùng toàn bộ test offline hiện có; chỉ đánh dấu `[x]` và ghi kết quả kiểm thử vào [tasks.md](../tasks.md) khi xanh `100%`.

---

## 3. Quy tắc viết Test gọn & ít vỡ

* **Test hành vi, không test chi tiết nội bộ:** Chỉ assert theo đầu vào → đầu ra, `HTTP status`, `error_code`, bản ghi DB và `audit_logs`; không khóa cứng hàm private hay cấu trúc phụ không thuộc `spec.md`.
* **Chạy thật mọi thành phần tất định:** `deterministic.py`, SQLite WAL + 3 Triggers (`db.py`), `security.py`, `BankService` phải chạy thật trên `tmp_path`. Chỉ thay thế lớp gọi mạng ngoài bằng `FakeLLMClient`.
* **Dùng chung fixture:** Tập trung tạo DB tạm, `FakeLLMClient`, và FastAPI `TestClient` trong `tests/conftest.py`; dùng chung `tests/fixtures/text_parity.json` cho cả Python và TypeScript.
* **Cô lập hoàn toàn test gọi API thật & kiểm chứng sớm 3 mốc:** Mọi test chạm Gemini API thật bắt buộc gắn `@pytest.mark.live_api` để luồng dev hằng ngày (`pytest -m "not live_api"`) luôn `0` tốn quota; không dồn kiểm chứng thật xuống cuối dự án mà chạy sớm tại `3` mốc: **`T06`** (`test_live_smoke.py` kiểm SDK/schema/TTS + `L001`), **`T08`** (tải & tách thật `120` đoạn PDF Band Descriptors), và **`T12`** (spot-check `5–6` bài `writing_benchmark.jsonl`) trước khi chạy nghiệm thu đầy đủ ở `T21`.
* **Thứ tự khóa nền tảng:** Hoàn tất `T01` → `T02` trước để cố định `schemas.py`, sau đó các nhóm `{T03, T04, T06, T09}` và nhánh P3 (`T11` → `{T12→T13, T14, T15a, T15b, T16}`) chạy song song không xung đột chữ ký hàm.

---

## 4. Lệnh kiểm thử chuẩn

```powershell
# 1. Chạy test của 1 task đang làm
pytest tests/unit/test_deterministic.py -v

# 2. Chạy toàn bộ hồi quy backend offline (0 API quota)
pytest -m "not live_api"

# 3. Kiểm tra kiểu, unit test & build frontend
cd frontend; npx tsc --noEmit; npx vitest run; npm run build

# 4. Chạy mốc kiểm chứng live sớm (T06, T12) và nghiệm thu đầy đủ (T21) khi có GEMINI_API_KEY trong .env
pytest -m live_api -v
```
