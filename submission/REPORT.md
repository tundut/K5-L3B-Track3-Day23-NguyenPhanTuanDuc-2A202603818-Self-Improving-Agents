# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock`, model ghi nhận trong trace: `qwen/qwen3-coder-30b-a3b-instruct` (seed `2311`) |
| Lý do chọn ngưỡng trước val | Khóa theo `templates/PREREG.template.json` trước khi tạo ứng viên: `min_net_gain = 4` (+10 pp trên 40 bài) để tránh nhiễu mẫu nhỏ; `max_broken = 2` và `max_protected_broken = 0` để chặn cải thiện tổng nhưng làm hỏng bài đang đạt/quan trọng; `max_critical = 0` và `smoke_required = 3` đảm bảo an toàn vận hành; `max_token_increase_pct = 20` tránh nhồi context; `require_significance = false`, `alpha = 0.10` vẫn theo dõi p và CI 90% nhưng không bác bỏ ngay với cỡ mẫu `n = 40`. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng `example_v1` (`used_example: false`) và không sửa tay (`edited_by_human: false`). Ứng viên `v1` sinh từ `submission/idea.json` qua `python run.py propose`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 43a80b9956d747720893a989cd937fc32749b303f78f50d3b8d0d315382524ec |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 5.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 9 / 3 / 11 |
| Hồi quy protected | 0 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,1460 |
| Khoảng tin cậy 90 % | 2,37 đến 27,50 pp |
| Δtoken | 8,94 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Cả 2 câu nối vào `system_prompt.md` đều xuất phát từ cụm `chunk:edge_empty` trên tập dev (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`): (1) Câu 1 (*"For chunking operations, reject empty input and nonpositive batch size instead of returning an empty list."*) dựa trên `issue.md` yêu cầu *"Reject empty input and nonpositive size"* trong khi `src/minilib.py` trả về `[]` khi đầu vào rỗng hoặc `size <= 0` làm trượt hidden test biên `edge_empty`. (2) Câu 2 (*"Ensure the slice range keeps the final partial batch."*) dựa trên `issue.md` (*"Divide items into batches and keep the final partial batch"*) và công thức `range(0, len(items)-size+1, size)` trong `src/minilib.py` bị cắt mất phần dư cuối. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (`exit_code = 1`). Lý do vi phạm: `Số bài bị làm hỏng c = 3 vượt ngưỡng tối đa 2` (ngưỡng `max_broken = 2` trong `PREREG.json`). Các ngưỡng còn lại đều đạt: `b - c = 6 >= 4` (`min_net_gain`), `c_protected = 0 <= 0` (`max_protected_broken`), `critical = 0 <= 0` (`max_critical`), `Δtoken = +8,94 % <= 20 %` (`max_token_increase_pct`); `require_significance = false` nên `p = 0,1460` không kích hoạt từ chối dù `> 0,10`. |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass:** dự đoán `+15.0 pp`, đo thật `+15,00 pp` (v0 đạt 20/40, v1 đạt 26/40, khớp đúng dự đoán vì giải quyết trọn vẹn 5 bài `chunk` trên val và cân bằng giữa các flip phụ). **Δtoken:** dự đoán `+5.0 %`, đo thật `+8,94 %` (466,55 lên 508,275 token/tác vụ), cao hơn dự đoán 3,94 điểm % do prompt dài hơn làm tăng nhẹ input token qua các lượt thử lại của tác vụ trượt. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 12 bài đổi kết quả (`b = 9`, `c = 3`, `c_protected = 0`): **Cải thiện (`b = 9`):** nhóm `chunk` gồm 5 bài (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`); các nhóm khác gồm `val-merge-config-ab1d9cd77f` (`merge_config`), `val-paginate-2f5a39369a` (`paginate`), `val-parse-ts-8ddd7cdd5c` (`parse_ts`), `val-round-money-a9c0827bec` (`round_money`). **Bị làm hỏng (`c = 3`):** `val-merge-config-70676c0963` (`merge_config`, `failed_tags: ['edge_none']`), `val-normalize-name-95239f00a4` (`normalize_name`, `failed_tags: ['edge_unicode']`), và `val-parse-ts-4d8fba89f8` (`parse_ts`, `failed_tags: ['edge_tz']`). Dù không làm hỏng bài protected, ứng viên gây hồi quy ở 3 họ không liên quan đến mục tiêu `chunk`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập val chỉ có `n = 40` tác vụ (số cặp bất đồng `m = b + c = 12`), nên khoảng tin cậy bootstrap 90 % rất rộng (`[2,37; 27,50]` pp) và McNemar exact chưa đạt ý nghĩa thống kê (`p = 0,1460 > 0,10`). Ngoài ra, nếu lặp nhiều lần và chọn ứng viên theo điểm val sẽ phát sinh thiên lệch chọn lọc (winner's curse), khiến kết quả val đánh giá quá cao hiệu năng tổng quát. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (tập held-out do giảng viên đo sau bước freeze trên `v0` và ứng viên đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Vì kết quả là **REJECT**, giữ nguyên `ACTIVE = v0` (đã xác nhận qua `rollback-drill` và `freeze`). Bước tiếp theo trên một chu kỳ mới: (1) giữ chặt 1 thay đổi nhưng tinh gọn/cô lập chỉ dẫn `chunk` dưới dạng skill hoặc câu điều kiện phạm vi hẹp để không làm nhiễu `merge_config`, `normalize_name`, `parse_ts`; (2) kiểm chứng lại trên tập val theo cặp (cùng mode, seed, budget, prereg khóa trước) và kiểm tra chéo trên phân mảnh độc lập (`val_b` / held-out sau freeze) để xác nhận `c <= 2` và không overfit. |
