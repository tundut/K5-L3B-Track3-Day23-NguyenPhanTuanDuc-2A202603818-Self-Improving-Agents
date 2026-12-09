import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _validate_branch(rows: list[dict], expected_version: str, expected_config_hash: str, lock: dict) -> dict[str, dict]:
    tasks_meta = lock["tasks"]
    by_id: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise EvidenceError("Dòng trace phải là JSON object")
        try:
            trace = TraceRow.from_dict(row)
        except (TypeError, ValueError) as exc:
            raise EvidenceError(str(exc)) from exc
        if trace.split != "val":
            raise EvidenceError("Trace gate phải thuộc tập val")
        if trace.version != expected_version:
            raise EvidenceError(f"Sai phiên bản trace: cần {expected_version}")
        if trace.config_hash != expected_config_hash:
            raise EvidenceError("Hash cấu hình không khớp khóa")
        if trace.task_id in by_id:
            raise EvidenceError(f"Trùng task_id trong nhánh {expected_version}: {trace.task_id}")
        if trace.task_id not in tasks_meta:
            raise EvidenceError(f"task_id ngoài khóa: {trace.task_id}")
        meta = tasks_meta[trace.task_id]
        if trace.task_hash != meta["sha256"]:
            raise EvidenceError(f"Hash tác vụ không khớp: {trace.task_id}")
        if trace.family != meta["family"]:
            raise EvidenceError(f"Family không khớp: {trace.task_id}")
        if trace.protected != meta["protected"]:
            raise EvidenceError(f"Cờ protected không khớp: {trace.task_id}")
        if trace.evaluator_hash != lock["evaluator_hash"]:
            raise EvidenceError("Hash evaluator không khớp khóa")
        if trace.budget_hash != lock["budget_hash"]:
            raise EvidenceError("Hash budget không khớp khóa")
        if trace.lock_hash != lock["lock_hash"]:
            raise EvidenceError("lock_hash không khớp khóa")
        call_ids = trace.usage.get("call_ids")
        if (
            not isinstance(call_ids, list)
            or not (1 <= len(call_ids) <= 3)
            or any(not isinstance(cid, str) or not cid for cid in call_ids)
            or len(set(call_ids)) != len(call_ids)
        ):
            raise EvidenceError("usage.call_ids phải gồm 1 đến 3 mã gọi khác nhau")
        if type(trace.pair_order) is not int or trace.pair_order < 0:
            raise EvidenceError("pair_order phải là số nguyên không âm")
        if not trace.run_id:
            raise EvidenceError("Thiếu run_id")
        by_id[trace.task_id] = row

    if set(by_id) != set(tasks_meta):
        raise EvidenceError(f"Thiếu tác vụ trong nhánh {expected_version}")
    return by_id


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(base, list) or not isinstance(cand, list) or not isinstance(lock, dict):
        raise EvidenceError("Đầu vào kiểm bằng chứng không hợp lệ")
    tasks_meta = lock.get("tasks")
    if not isinstance(tasks_meta, dict) or not tasks_meta:
        raise EvidenceError("Khóa thiếu danh sách tác vụ")
    for req_key in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"):
        if not lock.get(req_key):
            raise EvidenceError(f"Khóa thiếu trường {req_key}")

    base_map = _validate_branch(base, "v0", lock["base_hash"], lock)
    cand_map = _validate_branch(cand, "v1", lock["cand_hash"], lock)

    all_rows = list(base_map.values()) + list(cand_map.values())
    first = all_rows[0]
    expected_tuple = (first["mode"], first["model"], first["seed"], first["run_id"])
    for row in all_rows[1:]:
        if (row["mode"], row["model"], row["seed"], row["run_id"]) != expected_tuple:
            raise EvidenceError("Hai nhánh không cùng mode, model, seed hoặc run_id")

    for i, task_id in enumerate(sorted(tasks_meta)):
        b_order = base_map[task_id]["pair_order"]
        c_order = cand_map[task_id]["pair_order"]
        expected_orders = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if (b_order, c_order) != expected_orders:
            raise EvidenceError(f"Sai thứ tự ghép cặp pair_order tại {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for task_id in sorted(base_map):
        b_row = base_map[task_id]
        c_row = cand_map[task_id]
        v0_pass = bool(b_row["passed"])
        v1_pass = bool(c_row["passed"])
        is_prot = task_id in protected or bool(b_row.get("protected"))
        if v0_pass and v1_pass:
            n11 += 1
        elif not v0_pass and v1_pass:
            b += 1
            flips.append({
                "task_id": task_id,
                "family": b_row["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif v0_pass and not v1_pass:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": task_id,
                "family": b_row["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = math.ldexp(sum(math.comb(m, i) for i in range(k + 1)), -m)
    return min(1.0, 2.0 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {net_gain} nhỏ hơn ngưỡng tối thiểu {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng tối đa {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p = {stats['p_value']:.4f} vượt ngưỡng ý nghĩa alpha = {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
