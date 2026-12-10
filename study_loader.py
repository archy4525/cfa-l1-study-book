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


def _build_selectable_lines(page: fitz.Page, clip: fitz.Rect) -> list[list[dict]]:
    """Reconstruct reading-order lines with fraction bars (/) and superscripts (^) for clean copying."""
    cw = float(clip.width)
    raw_spans: list[dict] = []
    text_dict = page.get_text("dict", clip=clip)
    for block in text_dict.get("blocks") or []:
        if block.get("type") != 0:
            continue
        for line in block.get("lines") or []:
            for span in line.get("spans") or []:
                raw = span.get("text") or ""
                if not raw.strip():
                    continue
                x0, y0, x1, y1 = span.get("bbox") or (0, 0, 0, 0)
                if x1 <= clip.x0 or x0 >= clip.x1 or y1 <= clip.y0 or y0 >= clip.y1:
                    continue
                raw_spans.append(
                    {
                        "id": len(raw_spans),
                        "text": raw,
                        "x0": float(x0),
                        "y0": float(y0),
                        "x1": float(x1),
                        "y1": float(y1),
                        "size": float(span.get("size") or 10.0),
                        "pre": "",
                        "post": "",
                        "gap": False,
                        "synthetic": False,
                    }
                )

    if not raw_spans:
        return []

    # 1. Detect LaTeX horizontal fraction bars from vector drawings.
    bars: list[tuple[float, float, float]] = []
    for d in page.get_drawings() or []:
        rect = d.get("rect")
        if not rect:
            continue
        bw = float(rect.width)
        bh = float(rect.height)
        if bw < 3.5 or bw > cw * 0.55 or bh > 2.4:
            continue
        bx0, by0, bx1, by1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
        if bx1 <= clip.x0 or bx0 >= clip.x1 or by1 <= clip.y0 or by0 >= clip.y1:
            continue
        bars.append((bx0, (by0 + by1) / 2.0, bx1))
    bars.sort(key=lambda b: b[2] - b[0])

    used_ids: set[int] = set()
    items: list[dict] = []

    for bx0, by, bx1 in bars:
        bw = bx1 - bx0
        num: list[dict] = []
        den: list[dict] = []
        for s in raw_spans:
            if s["id"] in used_ids:
                continue
            sw = s["x1"] - s["x0"]
            if sw > bw + 18.0:
                continue
            cx = (s["x0"] + s["x1"]) / 2.0
            if cx < bx0 - 3.5 or cx > bx1 + 3.5:
                continue
            if -2.5 <= (by - s["y1"]) <= 12.0 and s["y0"] < by:
                num.append(s)
            elif -2.5 <= (s["y0"] - by) <= 12.0 and s["y1"] > by:
                den.append(s)
        if not num or not den or len(num) > 12 or len(den) > 12:
            continue

        num.sort(key=lambda s: (s["x0"], s["y0"]))
        den.sort(key=lambda s: (s["x0"], s["y0"]))
        for s in num + den:
            used_ids.add(s["id"])

        num_txt = "".join(s["text"] for s in num).strip()
        den_txt = "".join(s["text"] for s in den).strip()
        if re.search(r"[+\-−×·\s]", num_txt):
            num[0]["pre"] = "(" + num[0]["pre"]
            num[-1]["post"] = num[-1]["post"] + ")"
        if re.search(r"[+\-−×·\s]", den_txt):
            den[0]["pre"] = "(" + den[0]["pre"]
            den[-1]["post"] = den[-1]["post"] + ")"

        slash = {
            "id": -1,
            "text": "/",
            "x0": bx0,
            "y0": by - 2.0,
            "x1": bx1,
            "y1": by + 2.0,
            "size": 8.0,
            "pre": "",
            "post": "",
            "gap": False,
            "synthetic": True,
        }
        group_spans = num + [slash] + den
        items.append(
            {
                "kind": "frac",
                "x0": min(bx0, *(s["x0"] for s in num + den)),
                "x1": max(bx1, *(s["x1"] for s in num + den)),
                "y0": min(s["y0"] for s in num),
                "y1": max(s["y1"] for s in den),
                "y_mid": by,
                "size": max(s["size"] for s in num + den),
                "spans": group_spans,
            }
        )

    for s in raw_spans:
        if s["id"] in used_ids:
            continue
        items.append(
            {
                "kind": "span",
                "x0": s["x0"],
                "x1": s["x1"],
                "y0": s["y0"],
                "y1": s["y1"],
                "y_mid": (s["y0"] + s["y1"]) / 2.0,
                "size": s["size"],
                "spans": [s],
            }
        )

    # 2. Cluster items into visual lines in two passes:
    #    Pass 1 anchors baselines on normal-sized spans & fractions;
    #    Pass 2 snaps smaller superscripts/subscripts onto their parent line (or creates standalone caption lines).
    sizes = sorted(it["size"] for it in items if it["kind"] == "span")
    median_sz = sizes[len(sizes) // 2] if sizes else 10.0
    small_cutoff = median_sz * 0.86

    primary = sorted(
        [it for it in items if it["kind"] == "frac" or it["size"] >= small_cutoff],
        key=lambda it: (it["y_mid"], it["x0"]),
    )
    secondary = sorted(
        [it for it in items if it["kind"] == "span" and it["size"] < small_cutoff],
        key=lambda it: (it["y_mid"], it["x0"]),
    )

    lines: list[dict] = []

    def add_to_line(it: dict, allow_script: bool) -> None:
        it_h = max(1.0, it["y1"] - it["y0"])
        best_line = None
        best_dist = 1e9
        for ln in lines:
            ln_h = max(1.0, ln["y1"] - ln["y0"])
            overlap = min(it["y1"], ln["y1"]) - max(it["y0"], ln["y0"])
            dist = abs(it["y_mid"] - ln["y_mid"])
            base_sz = ln["base_size"]
            same = False
            if overlap >= 0.35 * min(it_h, ln_h) and dist <= max(base_sz * 0.95, 10.5):
                same = True
            elif (
                (it["kind"] == "frac" or ln["has_tall"])
                and (ln["y0"] <= it["y_mid"] <= ln["y1"])
                and dist <= max(ln_h * 0.55, base_sz * 1.4)
            ):
                same = True
            elif (
                allow_script
                and it["size"] <= base_sz * 0.86
                and ln["y0"] - it["size"] <= it["y0"] <= ln["y1"]
                and it["y1"] >= ln["y0"] - 3.0
                and dist <= max(ln_h * 0.65, base_sz * 1.1)
            ):
                same = True
            if same and dist < best_dist:
                best_dist = dist
                best_line = ln

        if best_line is None:
            lines.append(
                {
                    "y0": it["y0"],
                    "y1": it["y1"],
                    "y_mid": it["y_mid"],
                    "base_size": it["size"],
                    "has_tall": it["kind"] == "frac" or it_h >= max(it["size"] * 1.75, 18.0),
                    "items": [it],
                }
            )
        else:
            best_line["items"].append(it)
            if not allow_script or it["size"] >= best_line["base_size"] * 0.86:
                best_line["y0"] = min(best_line["y0"], it["y0"])
                best_line["y1"] = max(best_line["y1"], it["y1"])
                if it["size"] > best_line["base_size"]:
                    best_line["base_size"] = it["size"]
                if it["kind"] == "frac" or it_h >= max(best_line["base_size"] * 1.75, 18.0):
                    best_line["has_tall"] = True
                anchors = [
                    x["y_mid"]
                    for x in best_line["items"]
                    if x["kind"] == "frac" or x["size"] >= best_line["base_size"] * 0.86
                ]
                if anchors:
                    best_line["y_mid"] = sum(anchors) / len(anchors)

    for it in primary:
        add_to_line(it, allow_script=False)

    # Merge top-anchored TeX extensible delimiter lines (e.g. tall "( )", "[ ]", "∑") into the equation line below.
    lines.sort(key=lambda ln: ln["y_mid"])
    ext_chars = set("()[]{}|⟨⟩∑∏∫√")
    merged_lines: list[dict] = []
    idx = 0
    while idx < len(lines):
        ln = lines[idx]
        ln_chars = "".join(s["text"].strip() for it in ln["items"] for s in it["spans"])
        if (
            idx + 1 < len(lines)
            and ln_chars
            and all(ch in ext_chars for ch in ln_chars)
            and ln["y1"] >= lines[idx + 1]["y0"] - 6.0
            and (lines[idx + 1]["has_tall"] or (lines[idx + 1]["y1"] - lines[idx + 1]["y0"]) >= 16.0)
        ):
            nxt = lines[idx + 1]
            for it in ln["items"]:
                it["y1"] = max(it["y1"], nxt["y1"])
                for s in it["spans"]:
                    s["y1"] = max(s["y1"], nxt["y1"])
                nxt["items"].append(it)
            nxt["y0"] = min(nxt["y0"], ln["y0"])
            nxt["has_tall"] = True
            idx += 1
            continue
        merged_lines.append(ln)
        idx += 1
    lines = merged_lines

    for it in secondary:
        add_to_line(it, allow_script=True)

    lines.sort(key=lambda ln: ln["y_mid"])

    # 3. Sort each visual line left-to-right, detect superscripts (^), and mark spacing gaps.
    ordered_lines: list[list[dict]] = []
    for ln in lines:
        ln_items = sorted(ln["items"], key=lambda it: (it["x0"], it["y0"]))
        base_sz = ln["base_size"]
        line_mid = ln["y_mid"]

        sup_group: list[dict] = []

        def flush_sup() -> None:
            if not sup_group:
                return
            combined = "".join(s["text"] for s in sup_group).strip()
            if combined:
                if re.search(r"[/+\-−×·\s]", combined):
                    sup_group[0]["pre"] = "^(" + sup_group[0]["pre"]
                    sup_group[-1]["post"] = sup_group[-1]["post"] + ")"
                else:
                    sup_group[0]["pre"] = "^" + sup_group[0]["pre"]
            sup_group.clear()

        last_base: dict | None = None
        prev_item: dict | None = None
        flat_spans: list[dict] = []

        for it in ln_items:
            is_sup = False
            if (
                it["kind"] == "span"
                and last_base is not None
                and prev_item is not None
                and it["size"] <= base_sz * 0.84
                and -3.5 <= (it["x0"] - prev_item["x1"]) <= 10.0
                and it["y_mid"] < line_mid - base_sz * 0.20
                and it["y1"] < max(last_base["y1"], line_mid + base_sz * 0.35) - 1.8
            ):
                is_sup = True

            if is_sup:
                sup_group.extend(it["spans"])
            else:
                flush_sup()
                if it["kind"] == "frac" or it["size"] >= base_sz * 0.84:
                    last_base = it

            if flat_spans and not is_sup:
                prev_s = flat_spans[-1]
                cur_s = it["spans"][0]
                if (
                    not prev_s["synthetic"]
                    and not cur_s["synthetic"]
                    and not prev_s["text"].endswith(" ")
                    and not cur_s["text"].startswith(" ")
                    and (it["x0"] - prev_item["x1"]) > max(1.8, base_sz * 0.22)
                ):
                    cur_s["gap"] = True

            flat_spans.extend(it["spans"])
            prev_item = it

        flush_sup()
        if flat_spans:
            ordered_lines.append(flat_spans)

    return ordered_lines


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
        ordered_lines = _build_selectable_lines(page, clip)
    finally:
        doc.close()

    spans_html: list[str] = []
    for line_idx, line_spans in enumerate(ordered_lines):
        row_parts: list[str] = []
        for span in line_spans:
            left = max(0.0, min(100.0, ((span["x0"] - clip.x0) / cw) * 100.0))
            top = max(0.0, min(100.0, ((span["y0"] - clip.y0) / ch) * 100.0))
            width = max(0.2, ((span["x1"] - span["x0"]) / cw) * 100.0)
            height = max(0.5, ((span["y1"] - span["y0"]) / ch) * 100.0)
            fs_cqw = max(0.55, (float(span["size"]) / cw) * 100.0)
            attrs = [
                'class="t"',
                f'data-line="{line_idx}"',
                f'data-w="{width:.3f}"',
            ]
            if span["pre"]:
                attrs.append(f'data-pre="{html.escape(span["pre"], quote=True)}"')
            if span["post"]:
                attrs.append(f'data-post="{html.escape(span["post"], quote=True)}"')
            if span["gap"]:
                attrs.append('data-gap="1"')
            style = f"left:{left:.3f}%;top:{top:.3f}%;height:{height:.3f}%;font-size:{fs_cqw:.3f}cqw;"
            row_parts.append(
                f'<span {" ".join(attrs)} style="{style}">{html.escape(span["text"])}</span>'
            )
        if row_parts:
            spans_html.append("".join(row_parts) + "\n")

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
    line-height: 1.05;
    user-select: text;
    -webkit-user-select: text;
    cursor: text;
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
    <div class="text-layer" id="tl">{"".join(spans_html)}</div>
  </div>
  <script>
    (function () {{
      const wrap = document.getElementById("pw");
      const img = document.getElementById("pg");
      const tl = document.getElementById("tl");

      const alignSpans = () => {{
        if (!wrap || !tl) return;
        const w = wrap.getBoundingClientRect().width;
        if (w < 50) return;
        const spans = tl.querySelectorAll(".t[data-w]");
        for (const el of spans) {{
          el.style.transform = "";
          const nat = el.getBoundingClientRect().width;
          const target = w * (parseFloat(el.dataset.w || "0") / 100);
          if (nat > 0.5 && target > 0.5) {{
            const ratio = Math.max(0.45, Math.min(2.2, target / nat));
            el.style.transform = "scaleX(" + ratio.toFixed(4) + ")";
          }}
        }}
      }};

      const fit = () => {{
        if (!wrap) return;
        const h = Math.ceil(wrap.getBoundingClientRect().height) + 8;
        try {{
          if (window.frameElement && h > 100) window.frameElement.style.height = h + "px";
        }} catch (e) {{}}
        alignSpans();
      }};

      // Smart copy: preserves partial selections while restoring fractions (/), superscripts (^), and clean line breaks.
      document.addEventListener("copy", (e) => {{
        const sel = window.getSelection();
        if (!sel || sel.isCollapsed || !tl) return;
        const parts = [];
        let lastLine = null;
        for (let r = 0; r < sel.rangeCount; r++) {{
          const range = sel.getRangeAt(r);
          const walker = document.createTreeWalker(tl, NodeFilter.SHOW_TEXT);
          let node;
          while ((node = walker.nextNode())) {{
            if (!range.intersectsNode(node)) continue;
            const span = node.parentElement;
            if (!span || !span.classList.contains("t")) continue;
            const full = node.nodeValue || "";
            const start = (node === range.startContainer) ? range.startOffset : 0;
            const end = (node === range.endContainer) ? range.endOffset : full.length;
            const slice = full.slice(start, end);
            if (!slice) continue;
            const lineId = span.dataset.line || "";
            if (lastLine !== null && lineId !== lastLine) {{
              parts.push("\\n");
            }} else if (lastLine !== null && span.dataset.gap === "1" && start === 0) {{
              parts.push(" ");
            }}
            if (start === 0 && span.dataset.pre) parts.push(span.dataset.pre);
            parts.push(slice);
            if (end === full.length && span.dataset.post) parts.push(span.dataset.post);
            lastLine = lineId;
          }}
        }}
        const cleaned = parts.join("").replace(/[ \\t]+\\n/g, "\\n").trim();
        if (cleaned && e.clipboardData) {{
          e.clipboardData.setData("text/plain", cleaned);
          e.preventDefault();
        }}
      }});

      fit();
      if (img) img.addEventListener("load", fit);
      if (window.ResizeObserver && wrap) {{
        new ResizeObserver(fit).observe(wrap);
      }}
      window.addEventListener("load", fit);
      window.addEventListener("resize", fit);
      setTimeout(fit, 140);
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
