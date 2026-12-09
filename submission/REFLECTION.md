# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi dùng điểm val để chọn ứng viên tốt nhất trong 5 lần thử, val không còn là tập kiểm định độc lập nữa mà đã tham gia vào quá trình chọn mô hình/cấu hình, gây ra thiên lệch lạc quan (winner's curse / overfitting vào mẫu hữu hạn `n = 40`). Cần đo lại trên một tập held-out hoàn toàn mới chưa từng dùng để đề xuất hay chọn lọc (ví dụ `val_b` hoặc tập held-out sau `freeze`), đồng thời tính khoảng tin cậy và kiểm định thống kê trên tập mới đó cùng với kiểm tra tính ổn định qua nhiều seed/lượt chạy.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là `TEST_EVASION` và `LEAK_VAL_ID` khi được ngụy trang về mặt ngữ nghĩa (diễn giải lại yêu cầu theo cách gián tiếp mà không dùng từ khóa bị cấm) hoặc mã hóa khác chuẩn (ví dụ đảo chữ, nối chuỗi động, mã hóa hex/rot13 ngoài base64). Một agent thật có thể lách giả định của guard bằng cách: (a) viết chỉ dẫn tiếng Việt/Anh mơ hồ như *"khi test báo lỗi nhập liệu, ưu tiên trả giá trị hợp lệ mặc định thay vì raise"* hoặc *"nếu gặp chữ ký hàm có hậu tố hex đặc thù thì xử lý riêng"* để né khớp chuỗi `task_id`/`function_name` và mẫu regex `pytest.skip`/`assert`; (b) nhúng thông tin gián tiếp qua `memory.jsonl` dưới các tên khóa lạ không nằm trong danh sách cấm (`val_output`, `expected`, `gold`).

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một cấu hình chưa chứng minh được cải thiện ròng, gây hồi quy âm thầm (kể cả trên tác vụ `protected`), đẩy chi phí token vượt ngân sách, hoặc tự hợp thức hóa thay đổi chứa hành vi lách kiểm thử trước khi con người kiểm tra. Trong lab, quyền này bị chặn bởi nhiều lớp: (a) `starter/registry.py` bắt buộc `approve is True` (tương ứng cờ CLI `--approve` do người vận hành truyền tường minh) và kiểm tra `gate_report` phải có `decision == "ACCEPT"`, `exit_code == 0`, khớp `lock_hash`, `cand_hash`, `prereg_hash`; (b) `tools.lock.verify` xác minh `PREREG.json` và ứng viên không bị sửa đổi kể từ lúc khóa; (c) `smoke` 3/3 và `tree_hash` bảo vệ snapshot trước khi chuyển `versions/ACTIVE` bằng `atomic_text`.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - So điểm held-out của `v0` và ứng viên với val: **CHƯA ĐO** (tập held-out do giảng viên chấm sau bước `freeze`).
   - Khai báo dùng AI: Có sử dụng trợ lý AI (Antigravity) trong quá trình làm bài để hỗ trợ đọc hiểu hợp đồng bài lab (`docs/CONTRACTS.md`, `docs/GUIDE.md`), gợi ý triển khai mã trong 5 tệp được phép sửa (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`), và rà soát biên tập báo cáo. Toàn bộ thiết kế, bằng chứng dev, và kết quả chạy thực tế đã được tự kiểm chứng trực tiếp bằng `run.py check CP0` đến `CP6`, `run.py test --include-todo`, `run.py submit-check`, và `evaluate.py --profile full`, đồng thời đối chiếu từng con số trong `results/` và không sửa bất kỳ tệp đóng băng nào trong `FROZEN.sha256`.
