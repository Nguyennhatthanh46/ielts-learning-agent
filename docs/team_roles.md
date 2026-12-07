# PHÂN CÔNG VAI TRÒ & MẢNG PHỤ TRÁCH — DỰ ÁN ILA (`IELTS Learning Agent`)

> Đồng bộ `100%` với [spec.md](../spec.md) (`P1` scope), [plan.md](../plan.md) (`16` module backend phẳng + `11` tệp frontend phẳng) và [tasks.md](../tasks.md).

---

## 1. Bảng tổng quan phân công

| # | Thành viên | Use Cases | Mảng `K1–K8` đảm nhận | Mảng hệ thống chính |
| :-: | :--- | :--- | :--- | :--- |
| 1 | **Lê Thiện** | `UC-02`, `UC-10` | **`K1`**, **`K3`**, **`K8`** | LLM/TTS Client (`llm.py`), Security/RBAC/Audit (`security.py`), `UC-02` Writing, `UC-10` LangGraph + `SqliteSaver`, Teacher UI & Tổng hợp bàn giao |
| 2 | **Nguyễn Phước Thiện** | `UC-03`, `UC-04` | **`K2`**, **`K7`** | `BankService` & `KnowledgeIndex` (`knowledge.py`), CLI `prepare_assets.py`, `UC-03` Speaking, `UC-04` R/L Generation & Practice, R/L & Speaking UI |
| 3 | **Nguyễn Nhật Thành** | `UC-01` | **`K5`**, **`K7`** | Cấu hình dự án (`config.py`), `UC-01` Placement FSM, `app.py` REST Host, `PlacementPage` & Khung `evals/` |
| 4 | **Trần Khôi Nguyên** | `UC-05` | **`K4`** | Schemas/DTOs (`schemas.py`), SQLite WAL + Triggers + Seed + Retention (`db.py`), `UC-05` Memory & Study Plan (`uc05_memory_plan.py`), `PlanProgressPage` |
| 5 | **Hồ Văn Thành** | `UC-07` | **`K2`**, **`K6`** | Tính toán tất định & Parity Python ↔ TS (`deterministic.py` ↔ `textParity.ts`), `skills/`, Lõi Harness (`harness.py`: `ToolGateway`, `LoopDetector`, `RunTracer`, `AttemptService`, `AssistantAgent`), `UC-07` Parallel Council (`uc07_council.py` dùng `ThreadPoolExecutor`), Frontend Lead (`components.tsx`, `api.ts`, `App.tsx`, `WritingPage.tsx`) |

---

## 2. Ánh xạ Tệp nguồn & Mã Task (`tasks.md`)

| Thành viên | Tệp nguồn sở hữu chính | Mã Task (`tasks.md`) |
| :--- | :--- | :--- |
| **Lê Thiện** | `backend/security.py`, `backend/llm.py`, `backend/uc02_writing.py`, `backend/uc10_report_review.py`, `frontend/src/TeacherPage.tsx`, `README.md`, `AGENTS.md` | `T05`, `T06`, `T12`, `T16`, `T19f`, `T21` *(chính)* |
| **Nguyễn Phước Thiện** | `backend/knowledge.py`, `scripts/prepare_assets.py`, `backend/uc03_speaking.py`, `backend/uc04_reading_listening.py`, `frontend/src/ReadingListeningPage.tsx`, `frontend/src/SpeakingPage.tsx` | `T07`, `T08`, `T15a`, `T15b`, `T19b`, `T19d` |
| **Nguyễn Nhật Thành** | `pyproject.toml`, `backend/config.py`, `backend/uc01_placement.py`, `backend/app.py`, `frontend/src/PlacementPage.tsx`, `evals/*` | `T01`, `T14`, `T17`, `T19a`, `T20` |
| **Trần Khôi Nguyên** | `backend/schemas.py`, `backend/db.py`, `data/seed/demo_seed.json`, `backend/uc05_memory_plan.py`, `frontend/src/PlanProgressPage.tsx` | `T02`, `T04`, `T11`, `T19e` |
| **Hồ Văn Thành** | `backend/deterministic.py`, `tests/fixtures/text_parity.json`, `skills/*`, `backend/harness.py`, `backend/uc07_council.py`, `frontend/src/{main,App,api,textParity,components,WritingPage}.ts(x)` | `T03`, `T09`, `T10a`, `T10b`, `T13`, `T18`, `T19c` |

---

## 3. Quy ước Phối hợp Song song

1. **Khóa nền tảng sớm (`T01` → `T02` → `T03..T06`):** Hoàn tất `config.py`, `schemas.py`, `deterministic.py`, `db.py`, `security.py`, `llm.py` trước để các nhóm UC & Frontend chạy song song không xung đột.
2. **Đúng thứ tự DAG nghiệp vụ:** `T03`/`T04`/`T06`/`T09` chạy song song sau `T02`; ưu tiên `T09 → T10a` mở khóa `T11` (`uc05`), sau đó `T10b` (`AssistantAgent`) & `T18` chạy song song với P3; `T11` xong trước các UC khác; `T12` (`uc02`) xong trước `T13` (`uc07`); `T19a..T19f` chạy song song độc lập sau `T17` & `T18`.
3. **Tiêu chuẩn hoàn thành (`constitution.md`):** Mọi task chỉ đóng khi `pytest` / `vitest` đạt `100%` và đã cập nhật trạng thái vào [tasks.md](../tasks.md).
