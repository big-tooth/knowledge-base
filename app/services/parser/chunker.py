"""条款感知的文本切分器

按条款边界 + token 长度双重切分，保留条款号、章节标题、页码到 chunk 元数据。
支持页眉页脚过滤（重复短行 / 页码行）。
"""
import re
import logging
from collections import Counter

logger = logging.getLogger(__name__)

# ---- 正则模式 ----------------------------------------------------------

# 条款号：如 "4.1 General requirements" / "## 3.1.3 内径"（兼容 Markdown 标题）
_CLAUSE_RE = re.compile(r"^#{0,6}\s*(\d+(?:\.\d+)*)\s+(.+)$")

# 附录：如 "附录 A" / "Annex A" / "Annex B (normative)"（标题行，不以句号结尾）
_APPENDIX_RE = re.compile(
    r"^#{0,6}\s*(附录\s*[A-Z]|Annex\s*[A-Z])(?:\s*\([^)]*\))?\s*([^.]*?)\s*$",
    re.IGNORECASE,
)

# 页标记：<!-- PAGE N -->
_PAGE_MARKER_RE = re.compile(r"<!--\s*PAGE\s+(\d+)\s*-->")

# 页码行：纯数字 / "Page N" / "— N —" / "- 5 -"
_PAGE_NUM_RE = re.compile(
    r"^(?:[-–—]\s*)?(?:Page\s+)?\d{1,4}(?:\s*[-–—])?$",
    re.IGNORECASE,
)

# ---- Token 计数 ---------------------------------------------------------

_tokenizer = None
_tokenizer_unavailable = False


def count_tokens(text: str) -> int:
    """近似 token 计数：优先 tiktoken，降级为 len(text) // 3。"""
    global _tokenizer, _tokenizer_unavailable
    if _tokenizer is None and not _tokenizer_unavailable:
        try:
            import tiktoken  # type: ignore[import-untyped]

            _tokenizer = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _tokenizer_unavailable = True

    if _tokenizer is not None:
        return len(_tokenizer.encode(text))
    return max(1, len(text) // 3)


# ---- 公共入口 -----------------------------------------------------------

def chunk_text(
    markdown: str,
    chunk_size: int = 512,
    chunk_overlap: int = 64,
) -> list[dict]:
    """按条款边界 + token 长度双重切分 Markdown 文本。

    返回 chunk dict 列表，每个 dict 含：
      content, clause_no, section, page_no, token_count, chunk_index, metadata
    """
    if not markdown or not markdown.strip():
        return []

    # 1. 解析页面结构
    page_lines = _split_into_page_lines(markdown)

    # 2. 过滤页眉页脚
    page_lines = _filter_headers_footers(page_lines)
    if not page_lines:
        return []

    # 3. 按条款边界分组
    segments = _build_segments(page_lines)

    # 4. 逐段切分
    chunks: list[dict] = []
    for seg in segments:
        chunks.extend(_chunk_segment(seg, chunk_size, chunk_overlap))

    # 5. 分配 chunk_index
    for idx, chunk in enumerate(chunks):
        chunk["chunk_index"] = idx

    return chunks


# ---- 页面解析 -----------------------------------------------------------

def _split_into_page_lines(markdown: str) -> list[tuple[int | None, str]]:
    """解析 <!-- PAGE N --> 标记，返回 (page_no, line) 列表。"""
    result: list[tuple[int | None, str]] = []
    current_page: int | None = None

    for raw_line in markdown.split("\n"):
        match = _PAGE_MARKER_RE.match(raw_line.strip())
        if match:
            current_page = int(match.group(1))
            continue
        result.append((current_page, raw_line))

    return result


# ---- 页眉页脚过滤 -------------------------------------------------------

def _filter_headers_footers(
    page_lines: list[tuple[int | None, str]],
) -> list[tuple[int | None, str]]:
    """过滤重复出现的短行（标准号、页码等页眉页脚）。"""
    # 按页分组
    pages: dict[int | None, list[str]] = {}
    for page_no, line in page_lines:
        pages.setdefault(page_no, []).append(line)

    num_pages = len(pages)
    if num_pages < 3:
        return page_lines

    # 统计每条短行出现的页面集合
    line_pages: dict[str, set] = {}
    for page_no, lines in pages.items():
        seen: set[str] = set()
        for line in lines:
            s = line.strip()
            if s and len(s) < 100 and s not in seen:
                line_pages.setdefault(s, set()).add(page_no)
                seen.add(s)

    # 出现在 >= 50% 页面的短行视为页眉页脚
    threshold = max(3, num_pages // 2)
    repeated = {ln for ln, pgs in line_pages.items() if len(pgs) >= threshold}

    # 过滤
    result: list[tuple[int | None, str]] = []
    for page_no, line in page_lines:
        s = line.strip()
        if s in repeated:
            continue
        if _PAGE_NUM_RE.match(s):
            continue
        result.append((page_no, line))

    return result


# ---- 条款分组 -----------------------------------------------------------

def _build_segments(
    page_lines: list[tuple[int | None, str]],
) -> list[dict]:
    """按条款号边界将行分组为段落（segment）。

    每个 segment: {clause_no, section, lines: [(page_no, text), ...]}
    section 为当前条款标题（从条款行提取）。
    """
    segments: list[dict] = []
    current: dict | None = None

    for page_no, line in page_lines:
        stripped = line.strip()
        clause_match = _CLAUSE_RE.match(stripped)
        appendix_match = _APPENDIX_RE.match(stripped)

        if clause_match or appendix_match:
            # 保存前一段
            if current and current["lines"]:
                segments.append(current)

            # 开始新段
            if clause_match:
                clause_no = clause_match.group(1)
                title = clause_match.group(2).strip()
            elif appendix_match:
                clause_no = appendix_match.group(1).strip()
                title = appendix_match.group(2).strip()
            else:
                clause_no, title = "", ""

            current = {
                "clause_no": clause_no,
                "section": title or None,
                "lines": [(page_no, line)],
            }
        else:
            if current is None:
                current = {"clause_no": None, "section": None, "lines": []}
            current["lines"].append((page_no, line))

    if current and current["lines"]:
        segments.append(current)

    return segments


# ---- 段内切分 -----------------------------------------------------------

def _chunk_segment(
    segment: dict,
    chunk_size: int,
    chunk_overlap: int,
) -> list[dict]:
    """将一个条款段落切分为若干 chunk。"""
    lines: list[tuple[int | None, str]] = segment["lines"]
    paragraphs = _lines_to_paragraphs(lines)

    if not paragraphs:
        return []

    # 快速路径：整个段落不超过 chunk_size
    full_text = "\n\n".join(p[1] for p in paragraphs)
    total_tokens = count_tokens(full_text)
    if total_tokens <= chunk_size:
        return [
            _make_chunk(
                content=full_text,
                segment=segment,
                page_no=paragraphs[0][0],
                token_count=total_tokens,
            )
        ]

    # 贪心装箱：按段落打包
    chunks: list[dict] = []
    buf: list[tuple[int | None, str]] = []  # (page_no, text)
    buf_tokens = 0

    for para_page, para_text in paragraphs:
        para_tokens = count_tokens(para_text)

        # 单段超长 → 先冲刷缓冲，再按句子切分
        if para_tokens > chunk_size:
            if buf:
                chunks.append(_flush_buffer(buf, segment, buf_tokens))
                buf = _get_overlap_paragraphs(buf, chunk_overlap)
                buf_tokens = sum(count_tokens(t) for _, t in buf)
            chunks.extend(
                _split_long_paragraph(para_text, para_page, segment, chunk_size, chunk_overlap)
            )
            buf = []
            buf_tokens = 0
            continue

        # 装箱
        if buf_tokens + para_tokens > chunk_size and buf:
            chunks.append(_flush_buffer(buf, segment, buf_tokens))
            buf = _get_overlap_paragraphs(buf, chunk_overlap)
            buf_tokens = sum(count_tokens(t) for _, t in buf)

        buf.append((para_page, para_text))
        buf_tokens += para_tokens

    if buf:
        chunks.append(_flush_buffer(buf, segment, buf_tokens))

    return chunks


def _lines_to_paragraphs(
    lines: list[tuple[int | None, str]],
) -> list[tuple[int | None, str]]:
    """将行按空行分组为段落，返回 (page_no, paragraph_text) 列表。"""
    paragraphs: list[tuple[int | None, str]] = []
    buf: list[str] = []
    buf_page: int | None = None

    for page_no, line in lines:
        if not line.strip():
            if buf:
                paragraphs.append((buf_page, "\n".join(buf).strip()))
                buf = []
                buf_page = None
        else:
            if buf_page is None:
                buf_page = page_no
            buf.append(line)

    if buf:
        paragraphs.append((buf_page, "\n".join(buf).strip()))

    return [(p, t) for p, t in paragraphs if t]


def _flush_buffer(
    buf: list[tuple[int | None, str]],
    segment: dict,
    token_count: int,
) -> dict:
    """将缓冲区段落合并为一个 chunk dict。"""
    content = "\n\n".join(t for _, t in buf)
    return _make_chunk(
        content=content,
        segment=segment,
        page_no=buf[0][0] if buf else None,
        token_count=token_count,
    )


def _get_overlap_paragraphs(
    buf: list[tuple[int | None, str]],
    overlap_tokens: int,
) -> list[tuple[int | None, str]]:
    """从缓冲区尾部取 overlap_tokens 以内的段落作为重叠。"""
    result: list[tuple[int | None, str]] = []
    acc = 0
    for page_no, text in reversed(buf):
        t = count_tokens(text)
        if acc + t > overlap_tokens:
            break
        result.insert(0, (page_no, text))
        acc += t
    return result


def _split_long_paragraph(
    text: str,
    page_no: int | None,
    segment: dict,
    chunk_size: int,
    chunk_overlap: int,
) -> list[dict]:
    """将超长段落按句子边界切分为多个 chunk。"""
    sentences = re.split(r"(?<=[。！？.!?;；])\s+|\n+", text)
    sentences = [s.strip() for s in sentences if s.strip()]

    chunks: list[dict] = []
    buf: list[str] = []
    buf_tokens = 0

    for sent in sentences:
        sent_tokens = count_tokens(sent)

        # 单句仍超长 → 硬切
        if sent_tokens > chunk_size:
            if buf:
                content = " ".join(buf)
                chunks.append(
                    _make_chunk(content, segment, page_no, count_tokens(content))
                )
                buf = []
                buf_tokens = 0
            for i in range(0, len(sent), chunk_size * 3):
                piece = sent[i : i + chunk_size * 3]
                chunks.append(
                    _make_chunk(piece, segment, page_no, count_tokens(piece))
                )
            continue

        if buf_tokens + sent_tokens > chunk_size and buf:
            content = " ".join(buf)
            chunks.append(
                _make_chunk(content, segment, page_no, count_tokens(content))
            )
            # 重叠
            overlap_sents: list[str] = []
            acc = 0
            for s in reversed(buf):
                st = count_tokens(s)
                if acc + st > chunk_overlap:
                    break
                overlap_sents.insert(0, s)
                acc += st
            buf = overlap_sents
            buf_tokens = acc

        buf.append(sent)
        buf_tokens += sent_tokens

    if buf:
        content = " ".join(buf)
        chunks.append(_make_chunk(content, segment, page_no, count_tokens(content)))

    return chunks


def _make_chunk(
    content: str,
    segment: dict,
    page_no: int | None,
    token_count: int,
) -> dict:
    """构造标准 chunk dict。"""
    return {
        "content": content,
        "clause_no": segment["clause_no"],
        "section": segment["section"],
        "page_no": page_no,
        "token_count": token_count,
        "chunk_index": 0,  # 由 chunk_text 统一分配
        "metadata": {},
    }
