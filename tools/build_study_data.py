"""Build data/study_book.json from data/CFA_L1_Study_Book_FINAL_2026.pdf.

Extracts TOC chapters, sections, subsections, and cleaned per-page text so the
Streamlit reader can support:
- Dual view: crisp rendered original PDF page images + readable text view
- Full-text search across all 189 pages
- Context-aware DeepSeek Q&A grounded in the exact page/section being read
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "data" / "CFA_L1_Study_Book_FINAL_2026.pdf"
OUT_PATH = ROOT / "data" / "study_book.json"

HEADER_RE = re.compile(r"^CFA Level I Study Book\s+Chapter \d+\..*$", re.M)
FOOTER_RE = re.compile(r"^Source-bound\s*·\s*original materials\s*\d*\s*$", re.M)
STANDALONE_PAGE_NUM_RE = re.compile(r"^\s*\d{1,3}\s*$", re.M)


def split_bilingual(title: str) -> tuple[str, str]:
    clean = re.sub(r"\s+", " ", title).strip()
    if "｜" in clean:
        en, zh = clean.split("｜", 1)
        return en.strip(), zh.strip()
    if "|" in clean:
        en, zh = clean.split("|", 1)
        return en.strip(), zh.strip()
    return clean, ""


def clean_page_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    text = HEADER_RE.sub("", text)
    text = FOOTER_RE.sub("", text)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped in {"CFA Level I Study Book Contents", "Contents"}:
            continue
        if re.fullmatch(r"\d{1,3}", stripped):
            continue
        lines.append(line.rstrip())
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def heading_near_top(page: fitz.Page, title: str) -> bool:
    """Return True if the section title appears near the very top of the page."""
    en, _ = split_bilingual(title)
    words = [w for w in re.split(r"[^A-Za-z0-9]+", en) if len(w) > 2][:4]
    if not words:
        return True
    needle = " ".join(words[:2]).lower()
    height = page.rect.height or 792.0
    for block in page.get_text("blocks"):
        x0, y0, x1, y1, text, *_ = block
        if needle in text.lower():
            return y0 < height * 0.22
    return False


def build() -> dict:
    if not PDF_PATH.exists():
        raise FileNotFoundError(f"PDF not found at {PDF_PATH}")

    doc = fitz.open(PDF_PATH)
    page_count = doc.page_count
    toc = doc.get_toc()

    # Clean text for every 1-based PDF page.
    page_texts: dict[int, str] = {}
    for pno in range(1, page_count + 1):
        page_texts[pno] = clean_page_text(doc[pno - 1].get_text("text"))

    # Parse TOC into chapters (level 1), sections (level 2), subsections (level 3).
    chapters: list[dict] = []
    sections: list[dict] = []
    current_chapter: dict | None = None

    for level, title, page in toc:
        clean_title = re.sub(r"\s+", " ", title).strip()
        en, zh = split_bilingual(clean_title)
        if level == 1:
            chap_index = len(chapters) + 1
            chap_id = f"ch-{chap_index:02d}"
            current_chapter = {
                "id": chap_id,
                "index": chap_index,
                "title": clean_title,
                "title_en": en,
                "title_zh": zh,
                "start_page": int(page),
                "end_page": int(page),
                "section_ids": [],
            }
            chapters.append(current_chapter)
        elif level == 2 and current_chapter is not None:
            sec_num = len(current_chapter["section_ids"]) + 1
            sec_id = f"{current_chapter['id']}-s{sec_num:02d}"
            sec = {
                "id": sec_id,
                "chapter_id": current_chapter["id"],
                "chapter_title": current_chapter["title"],
                "title": clean_title,
                "title_en": en,
                "title_zh": zh,
                "start_page": int(page),
                "end_page": int(page),
                "subsections": [],
            }
            sections.append(sec)
            current_chapter["section_ids"].append(sec_id)
        elif level == 3 and sections:
            sections[-1]["subsections"].append({"title": clean_title, "page": int(page)})

    # Chapters with no level-2 sections (e.g., Terminology Index) get one whole-chapter section.
    for chap in chapters:
        if not chap["section_ids"]:
            sec_id = f"{chap['id']}-s01"
            sec = {
                "id": sec_id,
                "chapter_id": chap["id"],
                "chapter_title": chap["title"],
                "title": chap["title"],
                "title_en": chap["title_en"],
                "title_zh": chap["title_zh"],
                "start_page": chap["start_page"],
                "end_page": page_count,
                "subsections": [],
            }
            sections.append(sec)
            chap["section_ids"].append(sec_id)

    # Sort sections by appearance order (already TOC order) and compute end_page.
    for idx, chap in enumerate(chapters):
        if idx + 1 < len(chapters):
            next_start = chapters[idx + 1]["start_page"]
            chap["end_page"] = max(chap["start_page"], next_start - 1)
        else:
            chap["end_page"] = page_count

    chap_by_id = {c["id"]: c for c in chapters}
    for idx, sec in enumerate(sections):
        chap = chap_by_id[sec["chapter_id"]]
        if idx + 1 < len(sections) and sections[idx + 1]["chapter_id"] == sec["chapter_id"]:
            nxt = sections[idx + 1]
            nxt_page = nxt["start_page"]
            if nxt_page <= sec["start_page"]:
                sec["end_page"] = sec["start_page"]
            elif heading_near_top(doc[nxt_page - 1], nxt["title"]):
                sec["end_page"] = max(sec["start_page"], nxt_page - 1)
            else:
                # Next section starts mid-page, so this section's tail is also on nxt_page.
                sec["end_page"] = nxt_page
        else:
            sec["end_page"] = chap["end_page"]

        sec["pages"] = list(range(sec["start_page"], sec["end_page"] + 1))
        sec["text"] = "\n\n".join(
            f"[Page {p}]\n{page_texts[p]}" for p in sec["pages"] if page_texts.get(p)
        )

    # Map every page to its chapter and sections for instant search navigation.
    page_chapter: dict[int, str] = {}
    page_sections: dict[int, list[str]] = {p: [] for p in range(1, page_count + 1)}
    for chap in chapters:
        for p in range(chap["start_page"], chap["end_page"] + 1):
            page_chapter[p] = chap["id"]
    for sec in sections:
        for p in sec["pages"]:
            if sec["id"] not in page_sections[p]:
                page_sections[p].append(sec["id"])

    pages = [
        {
            "page": p,
            "chapter_id": page_chapter.get(p, ""),
            "section_ids": page_sections.get(p, []),
            "text": page_texts.get(p, ""),
        }
        for p in range(1, page_count + 1)
    ]

    data = {
        "meta": {
            "title": "CFA Level I Study Book",
            "subtitle": "Rebuilt from original source materials — Not an official CFA Institute publication.",
            "pdf_filename": PDF_PATH.name,
            "page_count": page_count,
            "chapter_count": len(chapters),
            "section_count": len(sections),
        },
        "chapters": chapters,
        "sections": sections,
        "pages": pages,
    }
    OUT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


if __name__ == "__main__":
    result = build()
    meta = result["meta"]
    print(
        f"Built {OUT_PATH.name}: {meta['page_count']} pages, "
        f"{meta['chapter_count']} chapters, {meta['section_count']} sections."
    )
    for ch in result["chapters"]:
        print(
            f"  {ch['index']:02d}. {ch['title']} "
            f"(p.{ch['start_page']}-{ch['end_page']}, {len(ch['section_ids'])} sections)"
        )
