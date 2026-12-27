"""Read a single log page in the sandbox, without scanning from the start."""

import codecs
import os
import re

_LEVEL = re.compile(
    r"\b(error|fatal|exception|panic|crashed|critical|warn(?:ing)?|info|notice|debug|trace)\b",
    re.IGNORECASE,
)
_ERROR = {"error", "fatal", "exception", "panic", "crashed", "critical"}


def error_text(text):
    """Keep continuation lines with their record, including beyond the jump list."""
    include = False
    errors = []
    for line in text.splitlines(keepends=True):
        if match := _LEVEL.search(line[:200]):
            include = match[1].lower() in _ERROR
        if include:
            errors.append(line)
    return "".join(errors)


def _utf16_page(fd, size, limit, start, end, encoding):
    # Keep offsets in file bytes, excluding the BOM from the displayed text.
    backwards = start is None
    limit = max(4, limit)
    if backwards:
        end = size if end is None else min(size, max(2, end))
        if end < size:
            end -= end % 2
        start = max(2, end - limit)
        start += start % 2
    else:
        start = min(size, max(2, start))
        start -= start % 2
        end = min(size, start + limit - limit % 2)
    raw = os.pread(fd, end - start, start)
    if backwards and start > 2 and len(raw) >= 2:
        # The preceding page owns a surrogate pair straddling the left edge.
        high_byte = 1 if encoding == "utf-16-le" else 0
        if 0xDC <= raw[high_byte] <= 0xDF:
            start += 2
            raw = raw[2:]
    decoder = codecs.getincrementaldecoder(encoding)("replace")
    text = decoder.decode(raw, final=end == size)
    end -= len(decoder.getstate()[0])

    # The worker feeds this page to a UTF-8 highlighter with the same byte limit.
    encoded = text.encode()
    if len(encoded) > limit:
        if backwards:
            tail = encoded[-limit:].decode("utf-8", "ignore")
            start += len(text[:-len(tail)].encode(encoding))
            text = tail
        else:
            text = encoded[:limit].decode("utf-8", "ignore")
            end = start + len(text.encode(encoding))
    if backwards and start > 2 and os.pread(fd, 2, start - 2) != "\n".encode(encoding):
        head, sep, tail = text.partition("\n")
        if tail:
            start += len((head + sep).encode(encoding))
            text = tail
    elif not backwards and end < size:
        head, sep, tail = text.rpartition("\n")
        if sep:
            end -= len(tail.encode(encoding))
            text = head + sep
    return (0 if start == 2 else start), end, text


def _utf8_page(fd, size, limit, start, end):
    if start is None:
        end = size if end is None else min(size, max(0, end))
        start = max(0, end - limit)
        raw = os.pread(fd, end - start, start)
        if start and os.pread(fd, 1, start - 1) != b"\n":
            skip = raw.find(b"\n") + 1
            if not 0 < skip < len(raw):
                # One oversized line. Align the edge to a UTF-8 code point.
                skip = 0
                while skip < min(3, len(raw) - 1) and raw[skip] & 0xC0 == 0x80:
                    skip += 1
            start += skip
            raw = raw[skip:]
    else:
        start = min(size, max(0, start))
        raw = os.pread(fd, limit, start)
        if start + len(raw) < size:
            boundary = raw.rfind(b"\n") + 1
            if boundary:
                raw = raw[:boundary]
            else:
                _, used = codecs.utf_8_decode(raw, "replace", False)
                raw = raw[:used]
        end = start + len(raw)

    return start, end, raw.decode("utf-8", "replace")


def read_page(fd, limit, *, start=None, end=None, level="All"):
    size = os.fstat(fd).st_size
    bom = os.pread(fd, 2, 0)
    if bom in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
        encoding = "utf-16-le" if bom == codecs.BOM_UTF16_LE else "utf-16-be"
        start, end, text = _utf16_page(fd, size, limit, start, end, encoding)
    else:
        start, end, text = _utf8_page(fd, size, limit, start, end)
    displayed, errors = [], []
    include = level == "All"
    lines = text.splitlines(keepends=True)
    counts = dict.fromkeys(("Errors", "Warnings", "Info", "Debug"), 0)
    timeline = {}
    for index, line in enumerate(lines):
        match = _LEVEL.search(line[:200])
        if match:
            word = match[1].lower()
            group = (
                "Errors"
                if word in _ERROR
                else "Warnings"
                if word.startswith("warn")
                else "Info"
                if word in ("info", "notice")
                else "Debug"
            )
            counts[group] += 1
            include = level in ("All", group)
            if include:
                line_no = len(displayed) + 1
                bin_no = index * 32 // len(lines)
                bucket = timeline.setdefault(bin_no, [line_no, 0, 0, 0, 0])
                if group == "Errors" and not bucket[1]:
                    bucket[0] = line_no
                bucket[("Errors", "Warnings", "Info", "Debug").index(group) + 1] += 1
                if group == "Errors" and len(errors) < 10000:
                    errors.append(line_no)
        if include:
            displayed.append(line)
    return {
        "text": "".join(displayed),
        "start": start,
        "end": end,
        "size": size,
        "errors": errors,
        "timeline": list(timeline.values()),
        "level": level,
        "counts": {"All": sum(counts.values()), **counts},
    }
