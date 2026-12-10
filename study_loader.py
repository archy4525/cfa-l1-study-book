"""Load CFA_L1_Study_Book_FINAL_2026.pdf (or pre-built JSON) for the Streamlit reader.

Provides:
- Chapter / section / subsection TOC tree covering all 189 pages
- Clean per-page text for full-text search and DeepSeek grounding
- On-demand crisp PNG page rendering via PyMuPDF (fitz)
"""

from __future__ import annotations

import base64
import html
import json
import re
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DEFAULT_PDF = DATA_DIR / "CFA_L1_Study_Book_FINAL_2026.pdf"
DEFAULT_JSON = DATA_DIR / "study_book.json"

HEADER_RE = re.compile(r"^CFA Level I Study Book\s+Chapter \d+\..*$", re.M)
FOOTER_RE = re.compile(r"^Source-bound\s*·\s*original materials\s*\d*\s*$", re.M)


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
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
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
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _heading_near_top(page: fitz.Page, title: str) -> bool:
    en, _ = split_bilingual(title)
    words = [w for w in re.split(r"[^A-Za-z0-9]+", en) if len(w) > 2][:4]
    if not words:
        return True
    needle = " ".join(words[:2]).lower()
    height = page.rect.height or 792.0
    for block in page.get_text("blocks"):
        _x0, y0, _x1, _y1, text, *_ = block
        if needle in text.lower():
            return y0 < height * 0.22
    return False


def parse_pdf(pdf_path: Path = DEFAULT_PDF) -> dict:
    if not pdf_path.exists():
        raise FileNotFoundError(f"找不到講義 PDF：{pdf_path}")

    doc = fitz.open(pdf_path)
    try:
        page_count = doc.page_count
        toc = doc.get_toc()
        page_texts = {
            pno: clean_page_text(doc[pno - 1].get_text("text"))
            for pno in range(1, page_count + 1)
        }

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

        for idx, chap in enumerate(chapters):
            if idx + 1 < len(chapters):
                chap["end_page"] = max(chap["start_page"], chapters[idx + 1]["start_page"] - 1)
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
                elif _heading_near_top(doc[nxt_page - 1], nxt["title"]):
                    sec["end_page"] = max(sec["start_page"], nxt_page - 1)
                else:
                    sec["end_page"] = nxt_page
            else:
                sec["end_page"] = chap["end_page"]

            sec["pages"] = list(range(sec["start_page"], sec["end_page"] + 1))
            sec["text"] = "\n\n".join(
                f"[Page {p}]\n{page_texts[p]}" for p in sec["pages"] if page_texts.get(p)
            )
    finally:
        doc.close()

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

    return {
        "meta": {
            "title": "CFA Level I Study Book",
            "subtitle": "Rebuilt from original source materials — Not an official CFA Institute publication.",
            "pdf_filename": pdf_path.name,
            "page_count": page_count,
            "chapter_count": len(chapters),
            "section_count": len(sections),
        },
        "chapters": chapters,
        "sections": sections,
        "pages": pages,
    }


def load_book() -> dict:
    """Load pre-built JSON if present; otherwise parse the bundled PDF directly."""
    if DEFAULT_JSON.exists():
        data = json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
        if data.get("chapters") and data.get("pages"):
            return data
    return parse_pdf(DEFAULT_PDF)


def pdf_available(pdf_path: Path = DEFAULT_PDF) -> bool:
    return pdf_path.exists()


def render_page_png(page_num: int, zoom: float = 2.0, pdf_path: Path = DEFAULT_PDF) -> bytes:
    """Render a 1-based PDF page into crisp PNG bytes."""
    doc = fitz.open(pdf_path)
    try:
        idx = max(0, min(doc.page_count - 1, int(page_num) - 1))
        page = doc[idx]
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def chapter_safe_margin(
    start_page: int,
    end_page: int,
    pad_pt: float = 18.0,
    max_ratio: float = 0.10,
    pdf_path: Path = DEFAULT_PDF,
) -> float:
    """Compute a uniform symmetric horizontal margin (in PDF points) safe across all pages in a chapter."""
    doc = fitz.open(pdf_path)
    try:
        s_idx = max(0, min(doc.page_count - 1, int(start_page) - 1))
        e_idx = max(s_idx, min(doc.page_count - 1, int(end_page) - 1))
        safe_m: float | None = None
        for idx in range(s_idx, e_idx + 1):
            page = doc[idx]
            pw = float(page.rect.width or 612.0)
            min_x = pw
            max_x = 0.0
            for block in page.get_text("dict").get("blocks") or []:
                bx0, _by0, bx1, _by1 = block.get("bbox") or (0, 0, pw, 0)
                if bx1 - bx0 >= pw * 0.94:
                    continue
                if bx1 > bx0:
                    min_x = min(min_x, float(bx0))
                    max_x = max(max_x, float(bx1))
            for d in page.get_drawings() or []:
                rect = d.get("rect")
                if not rect or rect.width >= pw * 0.94 or rect.width <= 0:
                    continue
                min_x = min(min_x, float(rect.x0))
                max_x = max(max_x, float(rect.x1))
            if max_x <= min_x:
                continue
            page_m = min(max(0.0, min_x - pad_pt), max(0.0, pw - max_x - pad_pt))
            page_m = min(page_m, pw * max_ratio)
            safe_m = page_m if safe_m is None else min(safe_m, page_m)
        return round(float(safe_m or 0.0), 2)
    finally:
        doc.close()


def render_page_selectable_html(
    page_num: int,
    zoom: float = 2.4,
    max_width_px: int = 1250,
    margin_trim_pt: float = 0.0,
    pdf_path: Path = DEFAULT_PDF,
) -> tuple[str, int]:
    """Render a high-resolution PDF page image with an exact transparent selectable text layer."""
    doc = fitz.open(pdf_path)
    try:
        idx = max(0, min(doc.page_count - 1, int(page_num) - 1))
        page = doc[idx]
        pw = float(page.rect.width or 612.0)
        ph = float(page.rect.height or 792.0)
        trim = max(0.0, min(float(margin_trim_pt or 0.0), pw * 0.12))
        clip = fitz.Rect(trim, 0.0, pw - trim, ph)
        cw = float(clip.width)
        ch = float(clip.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, alpha=False)
        b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
        text_dict = page.get_text("dict", clip=clip)
    finally:
        doc.close()

    spans_html: list[str] = []
    for block in text_dict.get("blocks") or []:
        if block.get("type") != 0:
            continue
        for line in block.get("lines") or []:
            line_spans = []
            for span in line.get("spans") or []:
                raw = span.get("text") or ""
                if not raw.strip():
                    continue
                x0, y0, x1, y1 = span.get("bbox") or (0, 0, 0, 0)
                left = max(0.0, min(100.0, ((x0 - clip.x0) / cw) * 100.0))
                top = max(0.0, min(100.0, ((y0 - clip.y0) / ch) * 100.0))
                width = max(0.2, ((x1 - x0) / cw) * 100.0)
                height = max(0.5, ((y1 - y0) / ch) * 100.0)
                fs_cqw = max(0.6, (float(span.get("size") or 10.0) / cw) * 100.0)
                line_spans.append(
                    f'<span class="t" style="left:{left:.3f}%;top:{top:.3f}%;'
                    f'width:{width:.3f}%;height:{height:.3f}%;font-size:{fs_cqw:.3f}cqw;">'
                    f"{html.escape(raw)}</span>"
                )
            if line_spans:
                spans_html.append("".join(line_spans) + "\n")

    est_height = int(max_width_px * (ch / cw)) + 16
    doc_html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {{
    margin: 0;
    padding: 0;
    background: transparent;
    overflow: hidden;
  }}
  .page-wrap {{
    position: relative;
    width: 100%;
    max-width: {max_width_px}px;
    margin: 0 auto;
    aspect-ratio: {cw:.2f} / {ch:.2f};
    container-type: inline-size;
    border: 1px solid rgba(49, 51, 63, 0.14);
    border-radius: 6px;
    overflow: hidden;
    background: #ffffff;
  }}
  .page-badge {{
    position: absolute;
    top: 8px;
    right: 10px;
    z-index: 5;
    padding: 2px 8px;
    font-family: sans-serif;
    font-size: 12px;
    color: rgba(49, 51, 63, 0.68);
    background: rgba(255, 255, 255, 0.88);
    border: 1px solid rgba(49, 51, 63, 0.14);
    border-radius: 999px;
    user-select: none;
    pointer-events: none;
  }}
  .page-wrap img {{
    display: block;
    width: 100%;
    height: 100%;
    user-select: none;
    -webkit-user-drag: none;
    pointer-events: none;
  }}
  .text-layer {{
    position: absolute;
    inset: 0;
    overflow: hidden;
    line-height: 1;
  }}
  .text-layer .t {{
    position: absolute;
    color: transparent;
    white-space: pre;
    cursor: text;
    user-select: text;
    -webkit-user-select: text;
    transform-origin: 0 0;
    font-family: sans-serif;
  }}
  .text-layer .t::selection {{
    background: rgba(37, 99, 235, 0.28);
    color: transparent;
  }}
</style>
</head>
<body>
  <div class="page-wrap" id="pw">
    <div class="page-badge">p.{page_num}</div>
    <img id="pg" src="data:image/png;base64,{b64}" alt="Page {page_num}" />
    <div class="text-layer">{"".join(spans_html)}</div>
  </div>
  <script>
    (function () {{
      const wrap = document.getElementById("pw");
      const img = document.getElementById("pg");
      const fit = () => {{
        if (!wrap) return;
        const h = Math.ceil(wrap.getBoundingClientRect().height) + 8;
        try {{
          if (window.frameElement && h > 100) window.frameElement.style.height = h + "px";
        }} catch (e) {{}}
      }};
      fit();
      if (img) img.addEventListener("load", fit);
      if (window.ResizeObserver && wrap) {{
        new ResizeObserver(fit).observe(wrap);
      }}
      window.addEventListener("load", fit);
      window.addEventListener("resize", fit);
      setTimeout(fit, 120);
    }})();
  </script>
</body>
</html>"""
    return doc_html, est_height


def page_text(book: dict, page_num: int) -> str:
    pages = book.get("pages") or []
    idx = int(page_num) - 1
    if 0 <= idx < len(pages):
        return pages[idx].get("text") or ""
    return ""


def chapter_context(book: dict, chapter: dict, ask: str, max_chars: int = 7200) -> str:
    """Build focused context from the active chapter, ranking pages by relevance to `ask`."""
    start_p = int(chapter.get("start_page") or 1)
    end_p = int(chapter.get("end_page") or start_p)
    sec_map = {s["id"]: s for s in book.get("sections") or []}
    outline_lines = []
    for sid in chapter.get("section_ids") or []:
        sec = sec_map.get(sid)
        if sec:
            outline_lines.append(f"- {sec['title']} (p.{sec['start_page']}–{sec['end_page']})")

    parts = [
        f"目前閱讀章節：{chapter.get('title', '')}（p.{start_p}–{end_p}）",
        "本章小節目錄：\n" + ("\n".join(outline_lines) or "（無）"),
    ]

    # Detect explicit page references like p.23 / p 23 / 第23頁 / 23頁.
    explicit_pages: list[int] = []
    for m in re.finditer(r"(?:p\.?\s*|第\s*)(\d{1,3})\s*頁?", ask or "", re.I):
        p = int(m.group(1))
        if start_p <= p <= end_p and p not in explicit_pages:
            explicit_pages.append(p)

    # Extract English words and Chinese bigrams to score pages in this chapter.
    en_tokens = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", ask or "")}
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", ask or "")
    zh_tokens: set[str] = set()
    for chunk in zh_chunks:
        for i in range(len(chunk) - 1):
            zh_tokens.add(chunk[i : i + 2])

    scored: list[tuple[int, int]] = []
    for p in range(start_p, end_p + 1):
        txt = page_text(book, p)
        low = txt.lower()
        score = 0
        if p in explicit_pages:
            score += 500
        for tok in en_tokens:
            if tok in low:
                score += 6 + min(4, low.count(tok))
        for tok in zh_tokens:
            if tok in txt:
                score += 4 + min(3, txt.count(tok))
        scored.append((score, p))

    scored.sort(key=lambda row: (-row[0], row[1]))
    chosen: list[int] = []
    if scored and scored[0][0] > 0:
        for score, p in scored:
            if score <= 0 or len(chosen) >= 4:
                break
            chosen.append(p)
        chosen.sort()
    else:
        # Broad chapter question: sample evenly across the chapter.
        span = list(range(start_p, end_p + 1))
        step = max(1, len(span) // 4)
        chosen = span[::step][:4]

    remaining = max_chars - sum(len(x) for x in parts)
    per_page_cap = max(1200, remaining // max(1, len(chosen)))
    for p in chosen:
        if remaining < 300:
            break
        txt = page_text(book, p)
        if txt:
            chunk = f"【第 {p} 頁原文】\n{txt[:min(per_page_cap, remaining)]}"
            parts.append(chunk)
            remaining -= len(chunk)

    return "\n\n".join(parts)


def search_pages(book: dict, query: str, limit: int = 40) -> list[dict]:
    term = (query or "").strip()
    if not term:
        return []
    lowered = term.lower()
    chap_map = {c["id"]: c for c in book.get("chapters") or []}
    sec_map = {s["id"]: s for s in book.get("sections") or []}
    hits: list[dict] = []
    for row in book.get("pages") or []:
        text = row.get("text") or ""
        pos = text.lower().find(lowered)
        if pos < 0:
            continue
        start = max(0, pos - 90)
        end = min(len(text), pos + len(term) + 140)
        snippet = re.sub(r"\s+", " ", text[start:end]).strip()
        if start > 0:
            snippet = "…" + snippet
        if end < len(text):
            snippet = snippet + "…"
        chap = chap_map.get(row.get("chapter_id") or "") or {}
        sec_ids = row.get("section_ids") or []
        sec = sec_map.get(sec_ids[0]) if sec_ids else {}
        hits.append(
            {
                "page": row["page"],
                "chapter_id": chap.get("id", ""),
                "chapter_title": chap.get("title", ""),
                "section_id": (sec or {}).get("id", ""),
                "section_title": (sec or {}).get("title", ""),
                "snippet": snippet,
            }
        )
        if len(hits) >= limit:
            break
    return hits
