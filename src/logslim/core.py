"""Core log compression and error extraction logic (zero external dependencies)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]|\x1b\][^\x07]*\x07")
TIMESTAMP_RE = re.compile(
    r"^\s*(?:\[?\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\]?|\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)\s*"
)
HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]{6,}")
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
ERROR_LINE_RE = re.compile(
    r"(?:^|\b)(?:ERROR|FATAL|CRITICAL|PANIC|EXCEPTION|TRACEBACK|FAIL(?:ED|URE)?|AssertionError|TypeError|ValueError|RuntimeError|SyntaxError|ReferenceError|KeyError|AttributeError|ImportError|ModuleNotFoundError|SEGFAULT|exit status [1-9]\d*)(?:\b|:)",
    re.IGNORECASE,
)
WARN_LINE_RE = re.compile(r"(?:^|\b)(?:WARN(?:ING)?|DEPRECATED)(?:\b|:)", re.IGNORECASE)
VENDOR_FRAME_RE = re.compile(
    r"(?:node_modules/|site-packages/|dist-packages/|/usr/lib/python|/opt/homebrew/Cellar/|internal/modules/|<frozen importlib)",
    re.IGNORECASE,
)
STACK_FRAME_RE = re.compile(
    r"^\s*(?:at\s+.+\(.+:\d+:\d+\)|File \".+\", line \d+|#\d+\s+0x|\s+goroutine \d+|[\w./-]+\.go:\d+)"
)


@dataclass
class SlimResult:
    lines: List[str] = field(default_factory=list)
    input_lines: int = 0
    output_lines: int = 0
    input_chars: int = 0
    output_chars: int = 0
    error_count: int = 0
    warning_count: int = 0
    collapsed_vendor_frames: int = 0
    deduped_lines: int = 0

    @property
    def est_input_tokens(self) -> int:
        return max(1, (self.input_chars + 3) // 4) if self.input_chars else 0

    @property
    def est_output_tokens(self) -> int:
        return max(1, (self.output_chars + 3) // 4) if self.output_chars else 0

    @property
    def reduction_pct(self) -> float:
        if self.input_chars <= 0:
            return 0.0
        saved = max(0, self.input_chars - self.output_chars)
        return round((saved / self.input_chars) * 100.0, 1)

    def to_dict(self) -> dict:
        return {
            "summary": {
                "input_lines": self.input_lines,
                "output_lines": self.output_lines,
                "est_input_tokens": self.est_input_tokens,
                "est_output_tokens": self.est_output_tokens,
                "reduction_pct": self.reduction_pct,
                "error_count": self.error_count,
                "warning_count": self.warning_count,
                "collapsed_vendor_frames": self.collapsed_vendor_frames,
                "deduped_lines": self.deduped_lines,
            },
            "lines": self.lines,
        }


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def normalize_for_dedup(line: str) -> str:
    s = TIMESTAMP_RE.sub("", line).strip()
    s = UUID_RE.sub("<UUID>", s)
    s = HEX_ADDR_RE.sub("<HEX>", s)
    return s


def try_compact_json_line(line: str) -> Optional[str]:
    stripped = line.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return None
    try:
        obj = json.loads(stripped)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    level = str(obj.get("level") or obj.get("severity") or obj.get("lvl") or "").upper()
    msg = obj.get("msg") or obj.get("message") or obj.get("error") or obj.get("err")
    if msg is None:
        return None
    extras = []
    for k in ("status", "code", "path", "method", "service", "component", "err", "error"):
        if k in obj and obj[k] is not None and str(obj[k]) != str(msg):
            extras.append(f"{k}={obj[k]}")
    prefix = f"[{level}] " if level else ""
    suffix = f" ({', '.join(extras[:4])})" if extras else ""
    return f"{prefix}{msg}{suffix}"


def slim_logs(
    raw_lines: Iterable[str],
    *,
    errors_only: bool = False,
    context: int = 2,
    max_lines: int = 200,
    keep_timestamps: bool = False,
    collapse_vendor: bool = True,
) -> SlimResult:
    raw_list = [l.rstrip("\r\n") for l in raw_lines]
    res = SlimResult(
        input_lines=len(raw_list),
        input_chars=sum(len(l) + 1 for l in raw_list),
    )
    if not raw_list:
        return res

    cleaned: List[str] = []
    for line in raw_list:
        s = strip_ansi(line)
        compact_json = try_compact_json_line(s)
        if compact_json is not None:
            s = compact_json
        elif not keep_timestamps:
            s = TIMESTAMP_RE.sub("", s)
        cleaned.append(s)

    # Count errors and warnings
    error_indices = set()
    for idx, line in enumerate(cleaned):
        if ERROR_LINE_RE.search(line):
            res.error_count += 1
            error_indices.add(idx)
        elif WARN_LINE_RE.search(line):
            res.warning_count += 1

    # Filter to error windows if errors_only is requested and errors exist
    if errors_only and error_indices:
        keep_indices = set()
        for idx in error_indices:
            start = max(0, idx - context)
            end = min(len(cleaned) - 1, idx + context)
            for j in range(start, end + 1):
                keep_indices.add(j)
            # Also include trailing stack frames after an error
            j = idx + 1
            while j < len(cleaned) and (
                STACK_FRAME_RE.match(cleaned[j]) or cleaned[j].startswith("    ")
            ):
                keep_indices.add(j)
                j += 1
        filtered: List[str] = []
        last_kept = -1
        for idx in sorted(keep_indices):
            if last_kept != -1 and idx > last_kept + 1:
                filtered.append(f"... ({idx - last_kept - 1} lines omitted) ...")
            filtered.append(cleaned[idx])
            last_kept = idx
    else:
        filtered = cleaned

    # Collapse vendor stack frames
    vendor_collapsed: List[str] = []
    vendor_run = 0
    for line in filtered:
        if collapse_vendor and VENDOR_FRAME_RE.search(line) and (
            STACK_FRAME_RE.match(line) or line.startswith("  ")
        ):
            vendor_run += 1
            res.collapsed_vendor_frames += 1
            continue
        if vendor_run > 0:
            vendor_collapsed.append(f"  ... ({vendor_run} vendor frames collapsed)")
            vendor_run = 0
        vendor_collapsed.append(line)
    if vendor_run > 0:
        vendor_collapsed.append(f"  ... ({vendor_run} vendor frames collapsed)")

    # Deduplicate consecutive identical normalized lines
    deduped: List[str] = []
    prev_norm: Optional[str] = None
    prev_raw: Optional[str] = None
    repeat_count = 0

    def flush_prev() -> None:
        nonlocal prev_raw, repeat_count
        if prev_raw is None:
            return
        if repeat_count > 1:
            deduped.append(f"{prev_raw}  [x{repeat_count}]")
            res.deduped_lines += repeat_count - 1
        else:
            deduped.append(prev_raw)

    for line in vendor_collapsed:
        if not line.strip():
            continue
        norm = normalize_for_dedup(line)
        if prev_norm is not None and norm == prev_norm:
            repeat_count += 1
        else:
            flush_prev()
            prev_norm = norm
            prev_raw = line
            repeat_count = 1
    flush_prev()

    # Enforce max_lines by keeping head + tail (tail usually holds the final crash)
    if max_lines > 0 and len(deduped) > max_lines:
        head_n = max(1, max_lines // 3)
        tail_n = max(1, max_lines - head_n - 1)
        omitted = len(deduped) - head_n - tail_n
        deduped = (
            deduped[:head_n]
            + [f"... ({omitted} compressed lines omitted to fit --max-lines {max_lines}) ..."]
            + deduped[-tail_n:]
        )

    res.lines = deduped
    res.output_lines = len(deduped)
    res.output_chars = sum(len(l) + 1 for l in deduped)
    return res
