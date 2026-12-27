"""Markdown-aware chunker preserving section headings, line numbers, and code blocks."""

import re

from pydantic import BaseModel

from app.core.config import get_settings

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*```")


class ChunkPayload(BaseModel):
    """Single Markdown-aware chunk with provenance metadata."""

    file_name: str
    section_heading: str
    chunk_index: int
    start_line: int
    end_line: int
    content: str


def _split_section_blocks(lines: list[str]) -> list[tuple[int, int, str]]:
    """Group section lines into atomic blocks (keeping fenced code blocks intact)."""
    blocks: list[tuple[int, int, str]] = []
    current_lines: list[str] = []
    block_start = 0
    in_fence = False

    for idx, line in enumerate(lines):
        if _FENCE_RE.match(line):
            if not in_fence:
                if current_lines and any(ln.strip() for ln in current_lines):
                    blocks.append((block_start, idx - 1, "\n".join(current_lines)))
                    current_lines = []
                in_fence = True
                block_start = idx
                current_lines.append(line)
            else:
                current_lines.append(line)
                blocks.append((block_start, idx, "\n".join(current_lines)))
                current_lines = []
                in_fence = False
                block_start = idx + 1
            continue

        if not in_fence and not line.strip():
            if current_lines:
                blocks.append((block_start, idx - 1, "\n".join(current_lines)))
                current_lines = []
            block_start = idx + 1
            continue

        if not current_lines:
            block_start = idx
        current_lines.append(line)

    if current_lines and any(ln.strip() for ln in current_lines):
        blocks.append((block_start, len(lines) - 1, "\n".join(current_lines)))

    return blocks


def chunk_markdown(
    file_name: str,
    text: str,
    max_chars: int | None = None,
    overlap_chars: int | None = None,
) -> list[ChunkPayload]:
    """Split Markdown text by #, ##, ### headings while keeping fenced code blocks intact."""
    cfg = get_settings()
    limit = max_chars if max_chars is not None else cfg.rag_chunk_max_chars
    overlap = overlap_chars if overlap_chars is not None else cfg.rag_chunk_overlap_chars

    raw_lines = text.splitlines()
    if not raw_lines:
        return []

    # Step 1: Split into heading-delimited sections (ignoring # inside fenced code blocks)
    sections: list[tuple[str, int, list[str]]] = []
    current_heading = "Introduction"
    section_start_line = 1
    section_lines: list[str] = []
    in_fence = False

    for line_no, line in enumerate(raw_lines, start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            section_lines.append(line)
            continue

        if not in_fence:
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                if any(ln.strip() for ln in section_lines):
                    sections.append((current_heading, section_start_line, section_lines))
                current_heading = heading_match.group(2).strip()
                section_start_line = line_no
                section_lines = [line]
                continue

        section_lines.append(line)

    if any(ln.strip() for ln in section_lines):
        sections.append((current_heading, section_start_line, section_lines))

    # Step 2: Pack blocks into chunks respecting max_chars & overlap_chars
    chunks: list[ChunkPayload] = []
    chunk_idx = 0

    for heading, base_line, sec_lines in sections:
        full_section = "\n".join(sec_lines).strip()
        if not full_section:
            continue

        if len(full_section) <= limit:
            chunks.append(
                ChunkPayload(
                    file_name=file_name,
                    section_heading=heading,
                    chunk_index=chunk_idx,
                    start_line=base_line,
                    end_line=base_line + len(sec_lines) - 1,
                    content=full_section,
                )
            )
            chunk_idx += 1
            continue

        blocks = _split_section_blocks(sec_lines)
        window: list[tuple[int, int, str]] = []
        window_len = 0

        for rel_start, rel_end, block_text in blocks:
            block_len = len(block_text)
            sep = 2 if window else 0
            if window and (window_len + sep + block_len > limit):
                chunk_text = "\n\n".join(b[2] for b in window).strip()
                chunks.append(
                    ChunkPayload(
                        file_name=file_name,
                        section_heading=heading,
                        chunk_index=chunk_idx,
                        start_line=base_line + window[0][0],
                        end_line=base_line + window[-1][1],
                        content=chunk_text,
                    )
                )
                chunk_idx += 1

                # Retain trailing blocks up to overlap_chars
                overlap_window: list[tuple[int, int, str]] = []
                overlap_len = 0
                for prev in reversed(window):
                    if overlap_len + len(prev[2]) <= overlap:
                        overlap_window.insert(0, prev)
                        overlap_len += len(prev[2]) + 2
                    else:
                        break
                window = overlap_window
                window_len = sum(len(b[2]) for b in window) + max(0, len(window) - 1) * 2

            window.append((rel_start, rel_end, block_text))
            window_len += (2 if len(window) > 1 else 0) + block_len

        if window:
            chunk_text = "\n\n".join(b[2] for b in window).strip()
            chunks.append(
                ChunkPayload(
                    file_name=file_name,
                    section_heading=heading,
                    chunk_index=chunk_idx,
                    start_line=base_line + window[0][0],
                    end_line=base_line + window[-1][1],
                    content=chunk_text,
                )
            )
            chunk_idx += 1

    return chunks
