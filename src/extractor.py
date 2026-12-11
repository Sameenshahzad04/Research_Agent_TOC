
"""Document, TOC, and Table Extraction Module.
Dynamically extracts:
1. Real Table of Contents (from PDF bookmarks, printed/table/numberless TOC pages, or DOCX headings).
2. Full text per section/page.
3. Tables converted to GitHub-flavored Markdown placed in their true sections.
No hardcoded TOCs.
"""
from collections import Counter
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import pdfplumber
from pypdf import PdfReader

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf  # type: ignore
    except ImportError:
        pymupdf = None  # type: ignore


class TableExtractor:
    """Extracts tables from documents and converts them to readable Markdown."""

    def extract_tables_from_pdf(self, file_path: Path) -> List[Dict[str, Any]]:
        tables = []
        try:
            with pdfplumber.open(str(file_path)) as pdf:
                for page_num, page in enumerate(pdf.pages):
                    page_tables = page.extract_tables()
                    for table_idx, table_data in enumerate(page_tables):
                        if table_data and len(table_data) > 1 and len(table_data[0]) > 1:
                            cleaned = self._clean_table_data(table_data)
                            md = self._convert_to_markdown(cleaned)
                            tables.append({
                                "page": page_num + 1,
                                "table_index": table_idx + 1,
                                "markdown": md,
                            })
        except Exception as e:
            print(f"[Warning] Failed to extract tables from PDF {file_path.name}: {e}")
        return tables

    def extract_tables_from_docx(self, file_path: Path) -> List[Dict[str, Any]]:
        tables = []
        try:
            doc = Document(str(file_path))
            for idx, table in enumerate(doc.tables):
                rows_data = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                if rows_data and len(rows_data) > 1:
                    cleaned = self._clean_table_data(rows_data)
                    tables.append({
                        "page": 0,
                        "table_index": idx + 1,
                        "markdown": self._convert_to_markdown(cleaned),
                    })
        except Exception as e:
            print(f"[Warning] Failed to extract tables from DOCX {file_path.name}: {e}")
        return tables

    def _clean_table_data(self, table_data: List[List[str]]) -> List[List[str]]:
        return [
            [("" if cell is None else " ".join(str(cell).split())) for cell in row]
            for row in table_data
        ]

    def _convert_to_markdown(self, table_data: List[List[str]]) -> str:
        if not table_data or len(table_data) < 2:
            return ""
        try:
            from tabulate import tabulate
            return tabulate(table_data[1:], headers=table_data[0], tablefmt="github")
        except Exception:
            header = "| " + " | ".join(str(c) for c in table_data[0]) + " |"
            sep = "| " + " | ".join("---" for _ in table_data[0]) + " |"
            rows = ["| " + " | ".join(str(c) for c in row) + " |" for row in table_data[1:]]
            return "\n".join([header, sep] + rows)

    def extract_all_tables(self, file_path: Path) -> List[Dict[str, Any]]:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return self.extract_tables_from_pdf(file_path)
        if ext in [".docx", ".doc"]:
            return self.extract_tables_from_docx(file_path)
        return []


def extract_text_from_pdf(file_path: Path) -> Dict[int, str]:
    """Returns mapping of 1-based PDF page_number -> extracted text."""
    pages: Dict[int, str] = {}
    if pymupdf is not None:
        try:
            doc = pymupdf.open(str(file_path))
            for idx, page in enumerate(doc):
                pages[idx + 1] = page.get_text().strip()
            return pages
        except Exception:
            pass

    try:
        reader = PdfReader(str(file_path))
        for idx, page in enumerate(reader.pages):
            pages[idx + 1] = (page.extract_text() or "").strip()
        return pages
    except Exception as e:
        print(f"[Error] PDF text extraction failed for {file_path.name}: {e}")
        return {}


def _parse_page_num_token(token: str) -> Optional[int]:
    """Parses a page number or start of a page range (e.g., '10' or '10-14')."""
    m = re.match(r"^(\d{1,3})(?:\s*[-–]\s*\d{1,3})?$", token.strip())
    if not m:
        return None
    val = int(m.group(1))
    return val if 1 <= val <= 999 else None


def _looks_like_toc_page(text: str) -> bool:
    """Structurally detects a TOC page via page-number line density and optional cue."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 3:
        return False

    numbered_endings = sum(
        1 for ln in lines
        if len(ln.split()) <= 15
        and re.search(r"(?:\s+|\.{2,}|…{1,})(\d{1,3}(?:\s*[-–]\s*\d{1,3})?)$", ln)
    )
    top_block = " ".join(lines[:4]).lower()
    has_cue = any(k in top_block for k in ("table of contents", "contents", "outline", "agenda", "index"))
    return numbered_endings >= 4 or (has_cue and numbered_endings >= 2)


def _extract_table_toc_entries(file_path: Path, max_pages: int = 15) -> List[Tuple[str, int]]:
    """Extracts (heading, printed_page) pairs from table-formatted TOC pages."""
    entries: List[Tuple[str, int]] = []
    try:
        with pdfplumber.open(str(file_path)) as pdf:
            for page in pdf.pages[:max_pages]:
                for table in page.extract_tables() or []:
                    for row in table:
                        if not row or len(row) < 2:
                            continue
                        cells = [" ".join(str(c).split()) for c in row if c is not None and str(c).strip()]
                        if len(cells) < 2:
                            continue
                        for idx, cell in enumerate(cells):
                            p_val = _parse_page_num_token(cell)
                            if p_val is not None and idx > 0:
                                title = " - ".join(cells[:idx]).strip(" .·…-")
                                if (
                                    title
                                    and title.lower() not in {"section", "topic", "chapter", "title", "contents", "page", "pages"}
                                ):
                                    entries.append((title, p_val))
                                break
    except Exception:
        pass
    return entries


def _detect_numberless_outline(pages_dict: Dict[int, str]) -> List[str]:
    """Extracts topic headings from early outline/contents pages that have no page numbers."""
    for p_num in sorted(pages_dict.keys())[:8]:
        lines = [ln.strip(" •·-–\t") for ln in pages_dict[p_num].splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        top_block = " ".join(lines[:3]).lower()
        if not any(k in top_block for k in ("table of contents", "contents", "outline", "agenda")):
            continue
        candidates = [
            ln for ln in lines[1:]
            if len(ln) >= 2 and len(ln.split()) <= 10 and not ln.endswith((".", "!", "?"))
        ]
        if len(candidates) >= 2:
            return candidates
    return []


def _build_sections_from_headings(
    headings: List[str],
    pages_dict: Dict[int, str],
    tables: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Slices combined PDF text by heading position when a TOC has no page numbers."""
    combined_text = "\n\n".join(
        f"--- [PDF Page {p}] ---\n{pages_dict[p]}"
        for p in sorted(pages_dict.keys())
        if pages_dict[p]
    )
    lower_text = combined_text.lower()
    positions: List[Tuple[int, str]] = []
    search_start = 0

    for h in headings:
        clean_h = re.sub(
            r"^(?:(?:chapter|section|part)\s+[a-z0-9]+|[ivxlcdm]+\.|\d+(?:\.\d+)?\.?)\s*",
            "",
            h,
            flags=re.IGNORECASE,
        ).strip().lower()
        query = clean_h if len(clean_h) >= 3 else h.lower()
        idx = lower_text.find(query, search_start)
        if idx != -1:
            positions.append((idx, h))
            search_start = idx + len(query)

    if len(positions) < 2:
        return [], {}

    outline: List[Dict[str, Any]] = []
    sections: Dict[str, Dict[str, Any]] = {}
    for i, (start_idx, sec_title) in enumerate(positions):
        end_idx = positions[i + 1][0] if i + 1 < len(positions) else len(combined_text)
        content = combined_text[start_idx:end_idx].strip()
        if not content:
            continue
        sec_id = f"sec_{i + 1}"
        summary = (content[:180].replace("\n", " ") + "...") if len(content) > 180 else content.replace("\n", " ")
        outline.append({"section_id": sec_id, "title": sec_title, "pages": [], "summary": summary})
        sections[sec_id] = {"title": sec_title, "content": content}

    if outline and tables:
        md_tables = [t["markdown"] for t in tables if t.get("markdown")]
        if md_tables:
            sections[outline[-1]["section_id"]]["content"] += "\n\n### Extracted Tables:\n" + "\n\n".join(md_tables)

    return outline, sections


def _detect_printed_toc(pages_dict: Dict[int, str], file_path: Optional[Path] = None) -> List[Tuple[str, int]]:
    """Extracts printed or table-based TOC entries across common text and numbering layouts."""
    toc_entries: List[Tuple[str, int]] = []
    in_toc = False

    single_line_re = re.compile(r"^(.+?)(?:\s+|\.{2,}|…{1,})(\d{1,3}(?:\s*[-–]\s*\d{1,3})?)$")
    heading_prefix_re = re.compile(
        r"^(?:(?:chapter|section|part|appendix|annex)\s+[a-z0-9]+|[ivxlcdm]+\.|(?<!\d)\d+(?:\.\d+)?\.?)\s+\S+",
        re.IGNORECASE,
    )
    short_title_re = re.compile(r"^[A-Za-z][A-Za-z0-9\s,&'()/-]{1,60}$")

    for p_num in sorted(pages_dict.keys())[:15]:
        text = pages_dict[p_num]
        if _looks_like_toc_page(text):
            in_toc = True
        elif not in_toc:
            continue

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        page_entries: List[Tuple[str, int]] = []
        non_toc_streak = 0

        for line in lines:
            if len(line.split()) > 15 or re.match(r"^\d+\.\d+\.\d+", line):
                if page_entries:
                    non_toc_streak += 1
                    if non_toc_streak >= 5:
                        break
                continue

            m = single_line_re.match(line)
            if m:
                title_part = re.sub(
                    r"\b(?:slides?|pages?|pp\.?)$", "", m.group(1), flags=re.I
                ).strip(" .·…-")
                p_val = _parse_page_num_token(m.group(2))
                if (
                    p_val is not None
                    and title_part
                    and len(title_part.split()) <= 14
                    and not re.fullmatch(r"[\d.\s-]+", title_part)
                ):
                    page_entries.append((title_part, p_val))
                    non_toc_streak = 0
                    continue

            if page_entries:
                non_toc_streak += 1
                if non_toc_streak >= 5:
                    break

        if not page_entries:
            slides_range_re = re.compile(
                r"^(?:slides?|pages?|pp\.?)\s*(\d{1,3}(?:\s*[-–]\s*\d{1,3})?)$",
                re.IGNORECASE,
            )
            i = 0
            while i < len(lines):
                line = lines[i]
                if len(line.split()) > 15 or re.match(r"^\d+\.\d+\.\d+", line):
                    i += 1
                    continue

                # Pattern A: Numbered agenda block ("01" -> "Company Overview" -> ... -> "Slides 3 - 6")
                if re.fullmatch(r"0?\d{1,2}", line) and i + 2 < len(lines):
                    sec_num = line
                    sec_title = lines[i + 1]
                    j = i + 2
                    while j < min(i + 5, len(lines)):
                        sm = slides_range_re.match(lines[j])
                        if sm:
                            p_val = _parse_page_num_token(sm.group(1))
                            if p_val is not None:
                                page_entries.append((f"{sec_num} {sec_title}", p_val))
                                i = j + 1
                                break
                        j += 1
                    else:
                        i += 1
                    continue

                # Pattern B: 3-line Roman ("I." -> "INTRODUCTION" -> "6")
                if re.match(r"^[IVXLCDM]+\.$", line) and i + 2 < len(lines):
                    p_val = _parse_page_num_token(lines[i + 2])
                    if p_val is not None:
                        page_entries.append((f"{line} {lines[i + 1]}", p_val))
                        i += 3
                        continue

                # Pattern C: 2-line Heading/Short title followed by a standalone page number
                if (
                    (heading_prefix_re.match(line) or short_title_re.match(line))
                    and not slides_range_re.match(line)
                    and i + 1 < len(lines)
                ):
                    p_val = _parse_page_num_token(lines[i + 1])
                    if p_val is not None:
                        if not (re.fullmatch(r"0\d", lines[i + 1]) and i + 2 < len(lines)):
                            page_entries.append((line, p_val))
                            i += 2
                            continue
                i += 1
        if page_entries:
            toc_entries.extend(page_entries)
        elif in_toc and toc_entries:
            break

    if file_path is not None and not toc_entries:
        seen = {t.lower() for t, _ in toc_entries}
        for title, p_val in _extract_table_toc_entries(file_path):
            if title.lower() not in seen:
                toc_entries.append((title, p_val))
                seen.add(title.lower())

    return toc_entries


def _find_page_offset(pages_dict: Dict[int, str], first_heading: str, first_printed_page: int) -> int:
    """Finds the offset between printed booklet page numbers and 1-based PDF page numbers."""
    clean = re.sub(
        r"^(?:(?:chapter|section|part)\s+[a-z0-9]+|[ivxlcdm]+\.|\d+(?:\.\d+)?\.?)\s*",
        "",
        first_heading,
        flags=re.IGNORECASE,
    ).strip()
    keyword = clean.split()[0].lower() if clean else ""
    for pdf_p, text in sorted(pages_dict.items()):
        if pdf_p <= 3:
            continue
        if keyword and keyword in "\n".join(text.splitlines()[:6]).lower():
            return pdf_p - first_printed_page
    return 0


def _build_pdf_sections_from_ranges(
    entries: List[Tuple[str, int]],
    total_pages: int,
    pages_dict: Dict[int, str],
    tables: List[Dict[str, Any]],
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Builds outline and section maps from ordered (title, start_page) entries."""
    outline: List[Dict[str, Any]] = []
    sections: Dict[str, Dict[str, Any]] = {}

    for idx, (title, raw_page) in enumerate(entries):
        start_p = max(1, raw_page + offset)
        if idx + 1 < len(entries):
            next_p = entries[idx + 1][1] + offset
            end_p = max(start_p, next_p - 1)
        else:
            end_p = total_pages
        p_range = list(range(start_p, min(end_p, total_pages) + 1))
        sec_id = f"sec_{idx + 1}"
        content, summary = _build_section_content(p_range, pages_dict, tables)
        outline.append({"section_id": sec_id, "title": title, "pages": p_range, "summary": summary})
        sections[sec_id] = {"title": title, "content": content}

    return outline, sections

"""
HOW STEP 2 WORKS — SEQUENCE CHECKLIST

1. Window: Scan sorted pages [:15] (first 15 pages).
2. Gatekeeper (_looks_like_toc_page):
* Checks if page looks like a TOC.
* If YES -> set in_toc = True.
* If NO and not in_toc -> skip page (continue).


3. Clean lines: Strip whitespace, drop empty lines; init page_entries = [], non_toc_streak = 0.
4. Single-line pass (for line in lines):
* Skip if > 15 words or starts with ^\d+.\d+.\d+ (increment non_toc_streak if page_entries non-empty; break if >= 5).
* Match single_line_re (Title ... Page / Range):
* Clean title, parse page number.
* Keep if valid page, non-empty title, <= 14 words, not just digits/dots/dashes.
* Append (title, p_val) to page_entries, reset non_toc_streak = 0.


* If no match and page_entries non-empty -> non_toc_streak += 1; break if >= 5.


5. Multi-line fallback (ONLY if not page_entries):
* While i < len(lines):
* Skip (> 15 words or ^\d+.\d+.\d+) -> i += 1.
* 3-line Roman: ^[IVXLCDM]+.$ at i and valid page at i + 2 -> append ("{line} {lines[i+1]}", p_val), i += 3.
* 2-line Heading/Short title: heading_prefix_re or short_title_re at i and valid page at i + 1 -> append (line, p_val), i += 2.
* Otherwise -> i += 1.




6. Page result check:
* If page_entries -> toc_entries.extend(page_entries).
* Elif in_toc and toc_entries -> break (TOC ended).


7. Table TOC pass (_extract_table_toc_entries):
* If file_path is given, scan tables on first 15 pages.
* Deduplicate by title.lower() against seen and append new (title, p_val) entries.


8. Return toc_entries -> then Step 2b finds offset on pdf_p > 3 (top 6 lines) and builds sections.
"""

def extract_pdf_toc_and_sections(
    file_path: Path, tables: List[Dict[str, Any]]
) -> Tuple[str, List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Dynamically extracts real TOC and sections from any PDF:
      1. Embedded PDF bookmarks.
      2. Printed / table-grid / numberless Table of Contents pages.
      3. Page-by-page fallback with repeating-header filtering.
    """
    pages_dict = extract_text_from_pdf(file_path)
    total_pages = len(pages_dict)
    doc_title = file_path.stem

    embedded_toc: List[Tuple[str, int]] = []
    if pymupdf is not None:
        try:
            doc = pymupdf.open(str(file_path))
            raw_toc = doc.get_toc()
            meaningful = [item for item in raw_toc if not re.match(r"^Page\s+\d+$", item[1].strip(), re.I)]
            embedded_toc = [(item[1].strip(), item[2]) for item in meaningful if item[0] == 1]
        except Exception as e:
            print(f"[Warning] Failed to extract embedded TOC from {file_path.name}: {e}")

    if embedded_toc:
        outline, sections = _build_pdf_sections_from_ranges(embedded_toc, total_pages, pages_dict, tables)
        return doc_title, outline, sections

    printed_toc = _detect_printed_toc(pages_dict, file_path)
    if len(printed_toc) >= 2:
        offset = _find_page_offset(pages_dict, printed_toc[0][0], printed_toc[0][1])
        outline, sections = _build_pdf_sections_from_ranges(
            printed_toc, total_pages, pages_dict, tables, offset=offset
        )
        return doc_title, outline, sections

    numberless_headings = _detect_numberless_outline(pages_dict)
    if numberless_headings:
        outline, sections = _build_sections_from_headings(numberless_headings, pages_dict, tables)
        if len(outline) >= 2:
            return doc_title, outline, sections

    line_counts = Counter(
        ln.strip()
        for txt in pages_dict.values()
        for ln in set(txt.splitlines()[:6] + txt.splitlines()[-3:])
        if ln.strip()
    )
    repeating_headers = {ln for ln, cnt in line_counts.items() if cnt >= 3}


    outline: List[Dict[str, Any]] = []
    sections: Dict[str, Dict[str, Any]] = {}
    for p, text in pages_dict.items():
        if not text:
            continue
        sec_id = f"page_{p}"
        non_header_lines = [
            ln.strip() for ln in text.splitlines()
            if ln.strip() and ln.strip() not in repeating_headers
        ]
        candidate = next(
            (ln for ln in non_header_lines if 2 <= len(ln) <= 80 and len(ln.split()) <= 10 and not re.fullmatch(r"\d+", ln)),
            non_header_lines[0] if non_header_lines else f"Page {p}",
        )
        title = f"Page {p}: {candidate[:70]}"
        content, summary = _build_section_content([p], pages_dict, tables)
        outline.append({"section_id": sec_id, "title": title, "pages": [p], "summary": summary})
        sections[sec_id] = {"title": title, "content": content}

    return doc_title, outline, sections


def _iter_docx_blocks(doc: Document):
    """Yields Paragraph and Table objects in exact document body order."""
    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def _group_docx_blocks(
    blocks: List[Tuple[str, str, str]],
    is_heading_fn,
    default_title: str,
) -> List[Tuple[str, List[str]]]:
    """Groups DOCX paragraphs and inline tables into titled sections."""
    grouped: List[Tuple[str, List[str]]] = []
    curr_title = default_title
    curr_items: List[str] = []

    for kind, style, content_item in blocks:
        if is_heading_fn(kind, style, content_item):
            if curr_items:
                grouped.append((curr_title, curr_items))
            curr_title = content_item
            curr_items = []
        else:
            curr_items.append(content_item)

    if curr_items or not grouped:
        grouped.append((curr_title, curr_items or [curr_title]))
    return grouped


def extract_docx_toc_and_sections(
    file_path: Path, tables: List[Dict[str, Any]]
) -> Tuple[str, List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Dynamically extracts TOC, sections, and inline-placed tables from a DOCX file:
      1. Word/Google Docs Heading styles (Heading 1 / Title).
      2. Typed Table of Contents or Roman/numbered section headings.
      3. Paragraph-chunk fallback (~1500 chars per section).
    """
    doc_title = file_path.stem
    blocks: List[Tuple[str, str, str]] = []
    table_extractor = TableExtractor()

    try:
        doc = Document(str(file_path))
        for block in _iter_docx_blocks(doc):
            if isinstance(block, Paragraph):
                txt = block.text.strip()
                if txt:
                    style = block.style.name if block.style and block.style.name else "Normal"
                    blocks.append(("para", style, txt))
            elif isinstance(block, Table):
                rows_data = [[cell.text.strip() for cell in row.cells] for row in block.rows]
                if rows_data and len(rows_data) > 1:
                    cleaned = table_extractor._clean_table_data(rows_data)
                    md = table_extractor._convert_to_markdown(cleaned)
                    if md:
                        blocks.append(("table", "Table", f"### Extracted Table:\n{md}"))
    except Exception:
        text = extract_text_from_docx(file_path)
        blocks = [("para", "Normal", line.strip()) for line in text.splitlines() if line.strip()]

    def _finalize(raw_sections: List[Tuple[str, List[str]]]):
        outline: List[Dict[str, Any]] = []
        sections: Dict[str, Dict[str, Any]] = {}
        for idx, (sec_title, body_items) in enumerate(raw_sections):
            sec_id = f"sec_{idx + 1}"
            content = "\n\n".join(body_items).strip()
            summary = (
                (content[:180].replace("\n", " ") + "...")
                if len(content) > 180
                else content.replace("\n", " ")
            )
            outline.append({"section_id": sec_id, "title": sec_title, "pages": [], "summary": summary})
            sections[sec_id] = {"title": sec_title, "content": content}
        return doc_title, outline, sections

    if any(kind == "para" and style in ("Heading 1", "Title") for kind, style, _ in blocks):
        grouped = _group_docx_blocks(
            blocks,
            is_heading_fn=lambda kind, style, _: kind == "para" and style in ("Heading 1", "Title"),
            default_title="Introduction",
        )
        return _finalize(grouped)

    heading_re = re.compile(r"^([IVXLCDM]+\.|\d+(?:\.\d+)?\.)\s+[A-Z0-9].{2,80}$")
    toc_titles = set()
    in_toc = False
    para_texts = [item for kind, _, item in blocks if kind == "para"]
    for txt in para_texts[:30]:
        if any(cue in txt.lower() for cue in ("table of contents", "contents", "outline")):
            in_toc = True
            continue
        if in_toc:
            cleaned = re.sub(r"\s+\d{1,3}$", "", txt).strip()
            if heading_re.match(cleaned):
                toc_titles.add(cleaned.lower())
            elif toc_titles:
                in_toc = False

    body_headings = {
        txt for txt in para_texts
        if (txt.lower() in toc_titles or heading_re.match(txt)) and not re.search(r"\s+\d{1,3}$", txt)
    }
    if len(body_headings) >= 2:
        grouped = _group_docx_blocks(
            blocks,
            is_heading_fn=lambda kind, _, item: kind == "para" and item in body_headings,
            default_title="Overview",
        )
        return _finalize(grouped)

    chunks: List[Tuple[str, List[str]]] = []
    curr_items: List[str] = []
    curr_len = 0
    for _, _, content_item in blocks:
        curr_items.append(content_item)
        curr_len += len(content_item)
        if curr_len >= 1500:
            first_label = next((x for x in curr_items if not x.startswith("### Extracted Table:")), curr_items[0])
            chunks.append((f"Part {len(chunks) + 1}: {first_label[:65]}", curr_items))
            curr_items = []
            curr_len = 0
    if curr_items:
        first_label = next((x for x in curr_items if not x.startswith("### Extracted Table:")), curr_items[0])
        chunks.append((f"Part {len(chunks) + 1}: {first_label[:65]}", curr_items))

    if not chunks:
        chunks = [(doc_title, ["(Empty document)"])]
    return _finalize(chunks)


def _build_section_content(
    p_range: List[int], pages_dict: Dict[int, str], tables: List[Dict[str, Any]]
) -> Tuple[str, str]:
    text_parts = []
    sec_tables = []
    for p in p_range:
        if p in pages_dict and pages_dict[p]:
            text_parts.append(f"--- [PDF Page {p}] ---\n{pages_dict[p]}")
        for t in tables:
            if t.get("page") == p:
                sec_tables.append(t.get("markdown", ""))

    content = "\n\n".join(text_parts)
    if sec_tables:
        content += "\n\n### Extracted Tables:\n" + "\n\n".join(sec_tables)

    summary = (content[:180].replace("\n", " ") + "...") if len(content) > 180 else content.replace("\n", " ")
    return content, summary


def extract_text_from_docx(file_path: Path) -> str:
    try:
        doc = Document(str(file_path))
        return "\n".join([p.text.strip() for p in doc.paragraphs if p.text.strip()])
    except Exception:
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(file_path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        texts = [
            node.text
            for node in root.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
            if node.text
        ]
        return "\n".join(texts)


def extract_text_from_txt(file_path: Path) -> str:
    try:
        return file_path.read_text(encoding="utf-8").strip()
    except Exception:
        return file_path.read_text(encoding="latin-1").strip()