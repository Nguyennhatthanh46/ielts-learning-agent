# Kho rubric local

Rubric được trích lúc cài đặt từ hai PDF trong `docs/writing_resources/`,
không phân phối lại text hoặc vector trong repository công khai.
Kết quả nằm ở `.local/rubric/rubric.json` và `.local/chroma/`.

Mỗi descriptor là một ô Task × criterion × band; có 80 ô cho hai Task,
band 0–9, phiên bản `2023-05`. Band 0 là quy tắc gộp được gắn cho từng
criterion. Key assessment criteria và quy tắc đọc bảng được lưu riêng,
không biến thành descriptor có band. Xem [lệnh chuẩn bị rubric](../../README.md#chuẩn-bị-rubric)
và [nguồn dữ liệu](../../docs/data_sources.md).
