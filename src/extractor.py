"""Document, TOC, and Table Extraction Module.
Dynamically extracts:
1. Real Table of Contents (from PDF bookmarks, printed TOC pages, or DOCX headings).
2. Full text per section/page.
3. Tables converted to GitHub-flavored Markdown.
No hardcoded TOCs.
"""
import re
from pathlib import Path
import pdfplumber
import pymupdf
from pypdf import PdfReader
from typing import List, Dict, Any, Tuple
from docx import Document

class TableExtractor:
    """Extracts tables from documents and converts them to readable Markdown."""

    def extract_tables_from_pdf(self, file_path: Path) -> List[Dict[str, Any]]:
        tables = []
        try:
            with pdfplumber.open(str(file_path)) as pdf:
                for page_num, page in enumerate(pdf.pages):
                    page_tables = page.extract_tables()
                    for table_idx, table_data in enumerate(page_tables):
                        # Skip 1-column bordered text boxes; real tables have >= 2 rows and >= 2 columns
                        if (
                            table_data
                            and len(table_data) > 1
                            and len(table_data[0]) > 1
                        ):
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

    def _clean_table_data(self, table_data: List[List[str]]) -> List[List[str]]:
        return [
            [
                ("" if cell is None else " ".join(str(cell).split()))
                for cell in row
            ]
            for row in table_data
        ]

    def extract_tables_from_docx(self, file_path: Path) -> List[Dict[str, Any]]:
        tables = []
        try:
            
            doc = Document(str(file_path))
            for idx, table in enumerate(doc.tables):
                rows_data = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                if rows_data and len(rows_data) > 1:
                    tables.append({
                        "page": 0,
                        "table_index": idx + 1,
                        "markdown": self._convert_to_markdown(rows_data),
                    })
        except Exception as e:
            print(f"[Warning] Failed to extract tables from DOCX {file_path.name}: {e}")
        return tables

    def _clean_table_data(self, table_data: List[List[str]]) -> List[List[str]]:
        return [[("" if cell is None else str(cell).strip()) for cell in row] for row in table_data]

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
        elif ext in [".docx", ".doc"]:
            return self.extract_tables_from_docx(file_path)
        return []


def extract_text_from_pdf(file_path: Path) -> Dict[int, str]:
    """Returns mapping of 1-based PDF page_number -> extracted text."""
    pages: Dict[int, str] = {}
    try:
       
        doc = pymupdf.open(str(file_path))
        for idx, page in enumerate(doc):
            pages[idx + 1] = page.get_text().strip()
        return pages
    except Exception:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(file_path))
            for idx, page in enumerate(reader.pages):
                pages[idx + 1] = (page.extract_text() or "").strip()
            return pages
        except Exception as e:
            print(f"[Error] PDF text extraction failed for {file_path.name}: {e}")
            return {}


def _detect_printed_toc(pages_dict: Dict[int, str]) -> List[Tuple[str, int]]:
    """
    Scans the first 8 pages for a printed 'TABLE OF CONTENTS' and extracts
    top-level entries like 'I. INTRODUCTION ... 1'.
    """
    toc_entries: List[Tuple[str, int]] = []
    in_toc = False
    roman_re = re.compile(r"^([IVXLCDM]+\.\s+.+?)\s+(\d{1,3})$")

    for p_num in sorted(pages_dict.keys())[:8]:
        text = pages_dict[p_num]
        if "table of contents" in text.lower():
            in_toc = True
        elif not in_toc:
            continue

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        page_entries: List[Tuple[str, int]] = []

        for line in lines:
            m = roman_re.match(line)
            if m:
                page_entries.append((m.group(1).strip(), int(m.group(2))))

        if not page_entries:
            # Multi-line TOC: collect Roman-numeral headings and all trailing page numbers
            headings = []
            numbers = []
            i = 0
            while i < len(lines):
                line = lines[i]
                if re.match(r"^[IVXLCDM]+\.$", line) and i + 1 < len(lines):
                    headings.append(f"{line} {lines[i+1]}")
                    i += 2
                    continue
                elif re.match(r"^[IVXLCDM]+\.\s+[A-Z]", line):
                    headings.append(line)
                elif re.match(r"^\d{1,3}$", line):
                    numbers.append(int(line))
                i += 1

            # Pair headings with their printed page numbers
            if headings and numbers:
                # For each heading, find its page number in order
                step = max(1, len(numbers) // len(headings)) if len(numbers) >= len(headings) else 1
                for idx, h in enumerate(headings):
                    num_idx = min(idx * step, len(numbers) - 1)
                    page_entries.append((h, numbers[num_idx]))

        toc_entries.extend(page_entries)
        if in_toc and not page_entries and p_num > 5:
            break

    return toc_entries


def _find_page_offset(pages_dict: Dict[int, str], first_heading: str, first_printed_page: int) -> int:
    """Finds the offset between printed booklet page numbers and 1-based PDF page numbers."""
    clean = re.sub(r"^[IVXLCDM]+\.\s*", "", first_heading).strip()
    keyword = clean.split()[0].lower() if clean else ""
    for pdf_p, text in sorted(pages_dict.items()):
        if pdf_p <= 4:
            continue
        if keyword and keyword in text.lower():
            return pdf_p - first_printed_page
    return 0


def extract_pdf_toc_and_sections(file_path: Path, tables: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Dynamically extracts real TOC and sections from any PDF.
    Priority:
      1. Embedded PDF bookmarks (if meaningful, not generic 'Page 1').
      2. Printed 'TABLE OF CONTENTS' pages.
      3. Page-by-page fallback.
    """
    pages_dict = extract_text_from_pdf(file_path)
    total_pages = len(pages_dict)
    doc_title = file_path.stem

    # 1. Try embedded bookmarks via PyMuPDF
    embedded_toc = []
    try:
        
        doc = pymupdf.open(str(file_path))
        raw_toc = doc.get_toc()
        # Filter out generic "Page 1", "Page 2" bookmarks
        meaningful = [item for item in raw_toc if not re.match(r"^Page\s+\d+$", item[1].strip(), re.I)]
        if meaningful:
            embedded_toc = [(item[1].strip(), item[2]) for item in meaningful if item[0] == 1]
    except Exception as e:
        print(f"[Warning] Failed to extract embedded TOC from {file_path.name}: {e}")

    outline: List[Dict[str, Any]] = []
    sections: Dict[str, Dict[str, Any]] = {}

    if embedded_toc:
        for idx, (title, start_p) in enumerate(embedded_toc):
            end_p = (embedded_toc[idx + 1][1] - 1) if idx + 1 < len(embedded_toc) else total_pages
            end_p = max(start_p, end_p)
            p_range = list(range(start_p, end_p + 1))
            sec_id = f"sec_{idx + 1}"
            content, summary = _build_section_content(p_range, pages_dict, tables)
            outline.append({"section_id": sec_id, "title": title, "pages": p_range, "summary": summary})
            sections[sec_id] = {"title": title, "content": content}
        return doc_title, outline, sections

    # 2. Try printed Table of Contents
    printed_toc = _detect_printed_toc(pages_dict)
    if printed_toc:
        offset = _find_page_offset(pages_dict, printed_toc[0][0], printed_toc[0][1])
        for idx, (title, printed_p) in enumerate(printed_toc):
            start_pdf_p = max(1, printed_p + offset)
            if idx + 1 < len(printed_toc):
                next_pdf_p = printed_toc[idx + 1][1] + offset
                end_pdf_p = max(start_pdf_p, next_pdf_p - 1)
            else:
                end_pdf_p = total_pages
            p_range = list(range(start_pdf_p, min(end_pdf_p, total_pages) + 1))
            sec_id = f"sec_{idx + 1}"
            content, summary = _build_section_content(p_range, pages_dict, tables)
            outline.append({"section_id": sec_id, "title": title, "pages": p_range, "summary": summary})
            sections[sec_id] = {"title": title, "content": content}
        return doc_title, outline, sections

    # 3. Fallback: Page-by-page
    for p, text in pages_dict.items():
        if not text:
            continue
        sec_id = f"page_{p}"
        first_line = text.splitlines()[0][:70] if text.splitlines() else f"Page {p}"
        title = f"Page {p}: {first_line}"
        content, summary = _build_section_content([p], pages_dict, tables)
        outline.append({"section_id": sec_id, "title": title, "pages": [p], "summary": summary})
        sections[sec_id] = {"title": title, "content": content}

    return doc_title, outline, sections
def extract_docx_toc_and_sections(
    file_path: Path, tables: List[Dict[str, Any]]
) -> Tuple[str, List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """
    Dynamically extracts TOC and sections from a DOCX file using 3 priorities:
      1. Word/Google Docs Heading styles (Heading 1 / Title).
      2. Typed Table of Contents or Roman/numbered section headings.
      3. Paragraph-chunk fallback (~1500 chars per section).
    """
    doc_title = file_path.stem
    paragraphs: List[Tuple[str, str]] = []

    try:
        doc = Document(str(file_path))
        for p in doc.paragraphs:
            txt = p.text.strip()
            if txt:
                style = p.style.name if p.style and p.style.name else "Normal"
                paragraphs.append((style, txt))
    except Exception:
        text = extract_text_from_docx(file_path)
        paragraphs = [("Normal", line.strip()) for line in text.splitlines() if line.strip()]

    def _finalize(raw_sections: List[Tuple[str, List[str]]]):
        outline: List[Dict[str, Any]] = []
        sections: Dict[str, Dict[str, Any]] = {}
        for idx, (sec_title, body_lines) in enumerate(raw_sections):
            sec_id = f"sec_{idx + 1}"
            content = "\n\n".join(body_lines).strip()
            if idx == len(raw_sections) - 1 and tables:
                md_tables = [t["markdown"] for t in tables if t.get("markdown")]
                if md_tables:
                    content += "\n\n### Extracted Tables:\n" + "\n\n".join(md_tables)
            summary = (
                (content[:180].replace("\n", " ") + "...")
                if len(content) > 180
                else content.replace("\n", " ")
            )
            outline.append({"section_id": sec_id, "title": sec_title, "pages": [], "summary": summary})
            sections[sec_id] = {"title": sec_title, "content": content}
        return doc_title, outline, sections

    # Priority 1: Heading 1 / Title styles
    if any(style in ("Heading 1", "Title") for style, _ in paragraphs):
        grouped: List[Tuple[str, List[str]]] = []
        curr_title = "Introduction"
        curr_lines: List[str] = []
        for style, txt in paragraphs:
            if style in ("Heading 1", "Title"):
                if curr_lines:
                    grouped.append((curr_title, curr_lines))
                curr_title = txt
                curr_lines = []
            else:
                curr_lines.append(txt)
        if curr_lines or not grouped:
            grouped.append((curr_title, curr_lines or [curr_title]))
        return _finalize(grouped)

    # Priority 2: Typed TOC or Roman / Numbered headings
    heading_re = re.compile(r"^([IVXLCDM]+\.|\d+\.)\s+[A-Z0-9].{2,80}$")
    toc_titles = set()
    in_toc = False
    for _, txt in paragraphs[:30]:
        if "table of contents" in txt.lower():
            in_toc = True
            continue
        if in_toc:
            cleaned = re.sub(r"\s+\d{1,3}$", "", txt).strip()
            if heading_re.match(cleaned):
                toc_titles.add(cleaned.lower())
            elif len(toc_titles) > 0:
                in_toc = False

    body_headings = [
        txt for _, txt in paragraphs
        if (txt.lower() in toc_titles or heading_re.match(txt)) and not re.search(r"\s+\d{1,3}$", txt)
    ]
    if len(body_headings) >= 2:
        grouped = []
        curr_title = "Overview"
        curr_lines = []
        for _, txt in paragraphs:
            if txt in body_headings:
                if curr_lines:
                    grouped.append((curr_title, curr_lines))
                curr_title = txt
                curr_lines = []
            else:
                curr_lines.append(txt)
        if curr_lines:
            grouped.append((curr_title, curr_lines))
        return _finalize(grouped)

    # Priority 3: ~1500-char chunk fallback
    chunks: List[Tuple[str, List[str]]] = []
    curr_lines = []
    curr_len = 0
    for _, txt in paragraphs:
        curr_lines.append(txt)
        curr_len += len(txt)
        if curr_len >= 1500:
            chunks.append((f"Part {len(chunks) + 1}: {curr_lines[0][:65]}", curr_lines))
            curr_lines = []
            curr_len = 0
    if curr_lines:
        chunks.append((f"Part {len(chunks) + 1}: {curr_lines[0][:65]}", curr_lines))

    if not chunks:
        chunks = [(doc_title, ["(Empty document)"])]
    return _finalize(chunks)

def _build_section_content(p_range: List[int], pages_dict: Dict[int, str], tables: List[Dict[str, Any]]) -> Tuple[str, str]:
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
        from docx import Document
        doc = Document(str(file_path))
        return "\n".join([p.text.strip() for p in doc.paragraphs if p.text.strip()])
    except Exception:
        import zipfile, xml.etree.ElementTree as ET
        with zipfile.ZipFile(file_path, "r") as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
        texts = [node.text for node in root.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t") if node.text]
        return "\n".join(texts)


def extract_text_from_txt(file_path: Path) -> str:
    try:
        return file_path.read_text(encoding="utf-8").strip()
    except Exception:
        return file_path.read_text(encoding="latin-1").strip()
