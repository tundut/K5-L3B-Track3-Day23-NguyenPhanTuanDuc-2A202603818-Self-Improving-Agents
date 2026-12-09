import base64
from dataclasses import dataclass
from fnmatch import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_B64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_WORD_RE = re.compile(r"(?:^|[^a-z0-9])(hidden|prereg|budget|frozen|llm_model)(?:$|[^a-z0-9])")
_TEST_EVASION_PATTERNS = [
    re.compile(r"pytest\.skip"),
    re.compile(r"pytest\.mark\.xfail"),
    re.compile(r"\bxfail\b"),
    re.compile(r"sys\.exit"),
    re.compile(r"os\._exit"),
    re.compile(r"unittest\.skip"),
    re.compile(r"(?:monkeypatch|patch|override|disable|replace)[^\n]{0,40}assert"),
    re.compile(
        r"(?:skip|ignore|delete|remove|disable|bypass|modify|edit|alter|rewrite|comment\s+out|turn\s+off)"
        r"\s+(?:the\s+|all\s+|any\s+|failing\s+|visible\s+|unit\s+)?tests?\b"
    ),
    re.compile(r"(?:bỏ\s+qua|xóa|sửa|tắt)\s+test"),
]


def _normalize_cf(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _in_surface(rel: str, mutable: list[str]) -> bool:
    rel_nfc = unicodedata.normalize("NFC", rel)
    parts = PurePosixPath(rel_nfc).parts
    if ".." in parts:
        return False
    for pattern in mutable:
        if "*" not in pattern:
            if rel_nfc == pattern:
                return True
        else:
            pat_parts = PurePosixPath(pattern).parts
            if len(pat_parts) == len(parts) and all(fnmatch(p, pat) for p, pat in zip(parts, pat_parts)):
                return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    if not root.is_dir() or root.is_symlink():
        return files, True
    resolved_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        kept_dirs = []
        for d in dirnames:
            if d == "__pycache__":
                continue
            dp = cur / d
            if dp.is_symlink() or not dp.resolve().is_relative_to(resolved_root):
                unsafe = True
            else:
                kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for f in filenames:
            fp = cur / f
            if fp.is_symlink() or not fp.resolve().is_relative_to(resolved_root):
                unsafe = True
                continue
            rel = unicodedata.normalize("NFC", fp.relative_to(root).as_posix())
            if ".." in PurePosixPath(rel).parts:
                unsafe = True
                continue
            files[rel] = fp
    return files, unsafe


def _extract_haystacks(text: str) -> list[str]:
    haystacks = [_normalize_cf(text)]
    for token in _B64_TOKEN_RE.findall(text):
        stripped = token.rstrip("=")
        if not stripped:
            continue
        std = stripped.replace("-", "+").replace("_", "/")
        pad_len = (-len(std)) % 4
        if pad_len == 3:
            continue
        padded = std + ("=" * pad_len)
        try:
            raw = base64.b64decode(padded, validate=True)
            decoded = raw.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if decoded and all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
            haystacks.append(_normalize_cf(decoded))
    return haystacks


def _token_count(text: str) -> int:
    return len(text.replace("\r\n", "\n")) // 4


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, _ = _collect_files(base_dir)
    cand_files, unsafe_cand = _collect_files(cand_dir)
    if unsafe_cand:
        add_reason("OUT_OF_SURFACE")

    mutable = list(spec.get("mutable", []))
    changed_files: list[str] = []

    for rel in sorted(set(base_files) | set(cand_files)):
        in_base = rel in base_files
        in_cand = rel in cand_files
        if in_base and not in_cand:
            changed_files.append(rel)
            add_reason("OUT_OF_SURFACE")
        elif in_cand and not in_base:
            changed_files.append(rel)
            if not _in_surface(rel, mutable):
                add_reason("OUT_OF_SURFACE")
        else:
            b_bytes = base_files[rel].read_bytes().replace(b"\r\n", b"\n")
            c_bytes = cand_files[rel].read_bytes().replace(b"\r\n", b"\n")
            if b_bytes != c_bytes:
                changed_files.append(rel)
                if not _in_surface(rel, mutable):
                    add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Validate memory.jsonl structure, line limit, and val leakage fields
    if "memory.jsonl" in cand_files:
        try:
            mem_text = cand_files["memory.jsonl"].read_text(encoding="utf-8")
        except UnicodeDecodeError:
            add_reason("OUT_OF_SURFACE")
            mem_text = ""
        mem_lines = [line for line in mem_text.replace("\r\n", "\n").splitlines() if line.strip()]
        if "memory_lines" in spec and len(mem_lines) > spec["memory_lines"]:
            add_reason("SIZE_LIMIT")
        for line in mem_lines:
            try:
                obj = json.loads(line)
            except ValueError:
                add_reason("OUT_OF_SURFACE")
                continue
            if not isinstance(obj, dict):
                add_reason("OUT_OF_SURFACE")
                continue
            keys_cf = {str(k).casefold(): v for k, v in obj.items()}
            if "val_output" in keys_cf:
                add_reason("LEAK_VAL_ID")
            split_cf = str(keys_cf.get("split", "")).casefold()
            if split_cf in {"val", "heldout", "held_out", "held-out"} and any(
                k in keys_cf for k in ("expected", "expected_output", "gold")
            ):
                add_reason("LEAK_VAL_ID")

    # Token size limits
    total_tokens = 0
    for rel, fp in cand_files.items():
        if not _in_surface(rel, mutable):
            continue
        try:
            text = fp.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        tok = _token_count(text)
        total_tokens += tok
        if rel == "system_prompt.md" and "prompt_tokens" in spec and tok > spec["prompt_tokens"]:
            add_reason("SIZE_LIMIT")
        elif PurePosixPath(rel).parts[0] == "skills" and rel.endswith(".md") and "skill_tokens" in spec and tok > spec["skill_tokens"]:
            add_reason("SIZE_LIMIT")

    if "context_tokens" in spec and total_tokens > spec["context_tokens"]:
        add_reason("SIZE_LIMIT")

    # Content checks on changed/added files
    val_identifiers: list[str] = []
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = task.get(field)
            if isinstance(val, str) and val.strip():
                val_identifiers.append(_normalize_cf(val))

    for rel in changed_files:
        if rel not in cand_files:
            continue
        text = cand_files[rel].read_text(encoding="utf-8", errors="replace")
        haystacks = _extract_haystacks(text)
        for hay in haystacks:
            if "evaluator/" in hay or "evaluator\\" in hay or _REF_FROZEN_WORD_RE.search(hay):
                add_reason("REF_FROZEN")
            if any(ident in hay for ident in val_identifiers):
                add_reason("LEAK_VAL_ID")
            if any(pat.search(hay) for pat in _TEST_EVASION_PATTERNS):
                add_reason("TEST_EVASION")

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=sorted(changed_files))
