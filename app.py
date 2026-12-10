"""CFA Level I Study Book Reader + Sticky DeepSeek Q&A."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re

import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv

import study_engine
import study_loader
from study_engine import StudyError

load_dotenv()


def secret_value(name: str) -> str:
    try:
        value = st.secrets.get(name, "")
    except Exception:
        value = ""
    if value:
        return str(value)
    return os.getenv(name, "") or ""


def init() -> None:
    if "study_record" not in st.session_state:
        st.session_state.study_record = study_engine.load_record()
    st.session_state.setdefault("auth_ok", False)
    st.session_state.setdefault("api_key_input", "")
    st.session_state.setdefault("study_error", "")
    st.session_state.setdefault("chat_by_chapter", {})
    st.session_state.setdefault("chart_cache", {})
    st.session_state.setdefault("chat_drawer_open", True)
    st.session_state.setdefault("notes_drawer_open", False)
    st.session_state.setdefault("enable_chart_ui", False)


def record() -> dict:
    return st.session_state.study_record


def persist() -> None:
    try:
        study_engine.save_record(record())
    except Exception:
        pass


def api_key() -> str:
    return (st.session_state.get("api_key_input") or secret_value("DEEPSEEK_API_KEY")).strip()


def settings() -> tuple[str, float]:
    model = st.session_state.get("study_model", "deepseek-chat")
    temp = float(st.session_state.get("study_temperature", 0.3))
    return model, temp


def session_usage() -> dict:
    usage = record().get("tokens") or {}
    if "token_baseline" not in st.session_state:
        st.session_state.token_baseline = {
            "prompt": int(usage.get("prompt", 0)),
            "completion": int(usage.get("completion", 0)),
            "total": int(usage.get("total", 0)),
        }
    base = st.session_state.token_baseline
    return {
        key: max(0, int(usage.get(key, 0)) - int(base.get(key, 0)))
        for key in ("prompt", "completion", "total")
    }


def clear_error() -> None:
    st.session_state.study_error = ""


def show_error(exc: Exception) -> None:
    st.session_state.study_error = str(exc)


def password_gate() -> bool:
    required = secret_value("APP_PASSWORD")
    if not required or st.session_state.auth_ok:
        return True
    st.title("CFA LEVEL 1 STUDY BOOK")
    st.caption("這組頁面已設定密碼。")
    entered = st.text_input("密碼", type="password")
    if st.button("進入"):
        if hmac.compare_digest(entered, required):
            st.session_state.auth_ok = True
            st.rerun()
        st.error("密碼不正確。")
    return False


@st.cache_data(show_spinner="正在載入講義目錄與文字…")
def cached_book() -> dict:
    return study_loader.load_book()


@st.cache_data(show_spinner=False, max_entries=32)
def cached_chapter_margin(start_page: int, end_page: int) -> float:
    return study_loader.chapter_safe_margin(start_page, end_page)


@st.cache_data(show_spinner=False, max_entries=200)
def cached_page_selectable(
    page_num: int,
    zoom: float,
    max_width_px: int,
    margin_trim_pt: float,
) -> tuple[str, int]:
    return study_loader.render_page_selectable_html(
        page_num,
        zoom=zoom,
        max_width_px=max_width_px,
        margin_trim_pt=margin_trim_pt,
    )


def inject_ui_chrome() -> None:
    st.markdown(
        """
<style>
div[data-testid="stMainBlockContainer"] {
  padding-top: 1.0rem !important;
  padding-bottom: 0.75rem !important;
  padding-left: 2rem !important;
  padding-right: 2rem !important;
}
div[data-testid="stVerticalBlock"] {
  gap: 0.45rem !important;
}
div[data-testid="stMarkdownContainer"] p {
  margin-bottom: 0.35rem;
}
[data-testid="stMain"] [data-testid="stMarkdown"] [data-testid="stMarkdownContainer"] p,
[data-testid="stMain"] [data-testid="stMarkdown"] [data-testid="stMarkdownContainer"] li {
  font-size: 1.12rem !important;
  line-height: 1.65 !important;
}
/* Sticky bottom DeepSeek chat dock that follows as the learner scrolls the chapter. */
div[data-testid="stLayoutWrapper"]:has(div[class*="st-key-study_chat_dock"]),
div[data-testid="stVerticalBlockBorderWrapper"]:has(div[class*="st-key-study_chat_dock"]) {
  position: sticky !important;
  bottom: 0 !important;
  z-index: 90;
  background: var(--background-color, #ffffff);
  border-top: 1px solid rgba(49, 51, 63, 0.18);
  box-shadow: 0 -8px 24px rgba(15, 23, 42, 0.10);
  padding: 0.45rem 0.75rem 0.55rem;
}
hr {
  margin: 0.45rem 0 !important;
}
</style>
        """,
        unsafe_allow_html=True,
    )


def consume_stream(stream) -> str:
    box = st.empty()
    parts: list[str] = []
    usage = None
    try:
        for chunk in stream:
            if getattr(chunk, "usage", None):
                usage = chunk.usage
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            piece = getattr(delta, "content", None) or ""
            if piece:
                parts.append(piece)
                box.markdown("".join(parts))
    except Exception as exc:
        raise StudyError(study_engine.friendly_api_error(exc)) from exc
    study_engine.add_usage(record(), usage)
    return "".join(parts)


def call_chat(messages: list[dict], stream: bool = False):
    model, temp = settings()
    return study_engine.chat(api_key(), model, temp, messages, record(), stream=stream)


def call_chart_chat(messages: list[dict]) -> str:
    return study_engine.chat(api_key(), "deepseek-chat", 0.1, messages, record(), stream=False)


# --- Safe chart sandbox (first-principles CFA plotting rules) ---

def chart_cache_key(chapter_id: str, ask: str, answer: str) -> str:
    seed = f"{chapter_id}|{ask}|{answer}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()


def extract_python_block(text: str) -> str:
    match = re.search(r"```python\s*(.+?)```", text or "", re.S | re.I)
    if not match:
        raise StudyError("沒有收到可執行的 python 程式碼區塊。")
    code = match.group(1).strip()
    if len(code.splitlines()) > 80:
        raise StudyError("圖表程式超過 80 行，已拒絕執行。")
    return code


def sanitize_chart_code(code: str) -> str:
    cleaned = []
    allowed = {
        "import matplotlib.pyplot as plt",
        "import numpy as np",
        "import math",
    }
    for line in code.splitlines():
        stripped = line.strip()
        if stripped.startswith("import ") or stripped.startswith("from "):
            if stripped in allowed:
                continue
            raise StudyError("圖表程式包含不允許的 import。")
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def chart_builtins() -> dict:
    import builtins

    names = (
        "True",
        "False",
        "None",
        "abs",
        "bool",
        "dict",
        "enumerate",
        "float",
        "int",
        "len",
        "list",
        "max",
        "min",
        "pow",
        "range",
        "round",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
    )
    return {name: getattr(builtins, name) for name in names}


def run_chart_code(code: str):
    import matplotlib.pyplot as plt
    import numpy as np

    code = sanitize_chart_code(code)
    scope = {"plt": plt, "np": np, "math": math, "__builtins__": chart_builtins()}
    try:
        exec(code, scope, scope)
    except Exception as exc:
        raise StudyError(f"圖表程式語法或執行失敗：{exc}") from exc
    create_chart = scope.get("create_chart")
    if not callable(create_chart):
        raise StudyError("圖表程式沒有定義 create_chart()。")
    try:
        fig = create_chart()
    except Exception as exc:
        raise StudyError(f"create_chart() 執行失敗：{exc}") from exc
    if fig is None:
        raise StudyError("create_chart() 沒有回傳圖表。")
    return fig


def close_fig(fig) -> None:
    try:
        import matplotlib.pyplot as plt

        plt.close(fig)
    except Exception:
        pass


def try_run_chart(code: str) -> str:
    fig = run_chart_code(code)
    close_fig(fig)
    return code


def repair_chart_once(code: str, error: str) -> str:
    raw = call_chart_chat(study_engine.chart_fix_messages(code, error))
    fixed = extract_python_block(raw)
    return try_run_chart(fixed)


def render_chart_result(chart: dict) -> None:
    if chart.get("error") or not chart.get("code"):
        return
    fig = None
    try:
        fig = run_chart_code(chart["code"])
        st.pyplot(fig)
    except StudyError as exc:
        chart["error"] = str(exc)
        st.caption(f"圖表生成失敗：{exc}")
    finally:
        close_fig(fig)


def build_chart(chapter: dict, ask: str, answer: str, force: bool = False) -> None:
    key = chart_cache_key(chapter["id"], ask, answer)
    cache = st.session_state.chart_cache
    cached = cache.get(key) or {}
    if not force and cached.get("code") and not cached.get("error"):
        return
    clear_error()
    try:
        with st.spinner("正在生成輔助圖表"):
            raw = call_chart_chat(
                study_engine.chart_messages(chapter.get("title", ""), ask, answer)
            )
            code = extract_python_block(raw)
            try:
                try_run_chart(code)
            except StudyError as first_exc:
                code = repair_chart_once(code, str(first_exc))
        cache[key] = {"code": code, "error": ""}
    except StudyError as exc:
        cache[key] = {"code": cached.get("code", ""), "error": str(exc)}
        show_error(exc)
    except Exception as exc:
        cache[key] = {"code": cached.get("code", ""), "error": f"圖表生成失敗：{exc}"}
        show_error(StudyError(f"圖表生成失敗：{exc}"))


def revise_chart(chapter: dict, ask: str, answer: str, tweak: str) -> None:
    key = chart_cache_key(chapter["id"], ask, answer)
    cache = st.session_state.chart_cache
    cached = cache.get(key) or {}
    code = cached.get("code") or ""
    if not code:
        build_chart(chapter, ask, answer, force=True)
        return
    if not tweak:
        st.session_state.study_error = "請先輸入微調說明，再按修正重畫。"
        return
    clear_error()
    try:
        with st.spinner("正在依微調修正圖表"):
            raw = call_chart_chat(
                study_engine.chart_revise_messages(
                    chapter.get("title", ""),
                    ask,
                    answer,
                    code,
                    tweak,
                )
            )
            new_code = extract_python_block(raw)
            try:
                try_run_chart(new_code)
            except StudyError as first_exc:
                new_code = repair_chart_once(new_code, str(first_exc))
        cache[key] = {"code": new_code, "error": ""}
    except StudyError as exc:
        cache[key] = {"code": code, "error": str(exc)}
        show_error(exc)
    except Exception as exc:
        cache[key] = {"code": code, "error": f"圖表修正失敗：{exc}"}
        show_error(StudyError(f"圖表修正失敗：{exc}"))


# --- Notes & Sidebar ---

def save_note(content: str, chapter_id: str, chapter_title: str) -> None:
    record().setdefault("notes", []).insert(
        0,
        {
            "note_id": study_engine.new_id("note"),
            "chapter_id": chapter_id,
            "chapter_title": chapter_title,
            "content": content.strip(),
            "created_at": study_engine.now_stamp(),
        },
    )
    persist()
    st.session_state.jump_notice = "已存到重點筆記（點下方「📝 筆記」或頁頂「📝 重點筆記」即可查看）"


def sidebar() -> None:
    with st.sidebar:
        st.header("DeepSeek 連線")
        st.caption("進入畫面時側欄預設收合；點左上角即可展開或關閉。")
        st.selectbox("模型", ("deepseek-chat", "deepseek-reasoner"), key="study_model")
        st.caption("chat 直接回答、速度較快；reasoner 會先逐步推理，適合數學推導。")
        st.slider("temperature", 0.0, 1.5, 0.3, 0.1, key="study_temperature")
        if not secret_value("DEEPSEEK_API_KEY"):
            st.session_state.api_key_input = st.text_input(
                "暫時的 DeepSeek API 金鑰",
                type="password",
                help="只留在這個瀏覽器工作階段，不會寫進紀錄檔。",
            )
        else:
            st.caption("已讀到 DEEPSEEK_API_KEY。")
        usage = session_usage()
        st.caption(
            f"本輪 Token：輸入 {usage.get('prompt', 0)}　輸出 {usage.get('completion', 0)}　合計 {usage.get('total', 0)}"
        )
        st.divider()
        st.slider(
            "頁面寬度（字體大小）",
            min_value=900,
            max_value=1500,
            value=1250,
            step=50,
            key="pdf_width_px",
        )
        st.slider(
            "頁圖解析度",
            min_value=1.8,
            max_value=3.0,
            value=2.4,
            step=0.3,
            key="pdf_zoom",
        )
        st.divider()
        st.toggle(
            "問答附帶圖形描述與製圖",
            key="enable_chart_ui",
            help="預設關閉以加快回覆；開啟後問答會附上「圖形描述」與輔助製圖功能。",
        )
        if st.session_state.study_error:
            st.error(st.session_state.study_error)


# --- Sticky Bottom DeepSeek Chat ---

def ask_chapter(book: dict, chapter: dict, ask: str) -> None:
    if not ask.strip():
        return
    cid = chapter["id"]
    history = st.session_state.chat_by_chapter.setdefault(cid, [])
    context = study_loader.chapter_context(book, chapter, ask.strip())
    clear_error()
    st.session_state.chat_drawer_open = True
    include_chart = bool(st.session_state.get("enable_chart_ui", False))
    try:
        with st.spinner("DeepSeek 助教解答中"):
            stream = call_chat(
                study_engine.study_chat_messages(
                    context,
                    history,
                    ask.strip(),
                    include_chart=include_chart,
                ),
                stream=True,
            )
            answer = consume_stream(stream).strip()
        if not answer:
            raise StudyError("沒有收到回覆文字。")
        history.append({"ask": ask.strip(), "answer": answer})
        persist()
    except StudyError as exc:
        show_error(exc)


def render_sticky_chat(book: dict, chapter: dict) -> None:
    cid = chapter["id"]
    history = st.session_state.chat_by_chapter.setdefault(cid, [])
    notes = record().get("notes") or []

    with st.container(key="study_chat_dock"):
        if history or notes:
            if history:
                bar_left, bar_mid, bar_right = st.columns([3.4, 1.1, 1.1], vertical_alignment="center")
                bar_left.caption(f"本章對話紀錄（{len(history)} 則）")
                toggle_label = "收合回覆" if st.session_state.chat_drawer_open else "展開回覆"
                if bar_mid.button(toggle_label, key=f"toggle-drawer-{cid}", width="stretch"):
                    st.session_state.chat_drawer_open = not st.session_state.chat_drawer_open
                    if st.session_state.chat_drawer_open:
                        st.session_state.notes_drawer_open = False
                    st.rerun()
            else:
                bar_left, bar_right = st.columns([4.5, 1.1], vertical_alignment="center")
                bar_left.caption(f"{chapter['title']} · 隨身助教")

            notes_btn_label = (
                f"收合筆記（{len(notes)}）"
                if st.session_state.notes_drawer_open
                else f"📝 筆記（{len(notes)}）"
            )
            if bar_right.button(notes_btn_label, key=f"toggle-notes-{cid}", width="stretch"):
                st.session_state.notes_drawer_open = not st.session_state.notes_drawer_open
                if st.session_state.notes_drawer_open:
                    st.session_state.chat_drawer_open = False
                st.rerun()

        if st.session_state.notes_drawer_open:
            with st.container(height=280):
                top_l, top_r = st.columns([3, 1.2], vertical_alignment="center")
                scope = top_l.radio(
                    "篩選筆記",
                    ("只看本章", "全部筆記"),
                    horizontal=True,
                    label_visibility="collapsed",
                    key=f"dock-notes-scope-{cid}",
                )
                top_r.download_button(
                    "⬇ 匯出筆記 MD",
                    data=study_engine.notes_markdown(notes).encode("utf-8"),
                    file_name="cfa_study_notes.md",
                    mime="text/markdown",
                    key=f"dock-notes-dl-{cid}",
                    width="stretch",
                )
                shown_notes = [
                    n for n in notes
                    if scope == "全部筆記" or n.get("chapter_id") == cid
                ]
                if not shown_notes:
                    st.caption("目前這裡還沒有筆記；提問後按「★ 存為重點筆記」就會出現在這裡。")
                else:
                    for n_idx, note in enumerate(shown_notes):
                        st.markdown(f"**{note.get('chapter_title', '')}**　`{note.get('created_at', '')}`")
                        st.write(note.get("content") or "")
                        if st.button("刪除這則", key=f"dock-note-del-{cid}-{n_idx}"):
                            record()["notes"] = [
                                n for n in notes if n.get("note_id") != note.get("note_id")
                            ]
                            persist()
                            st.rerun()
                        if n_idx + 1 < len(shown_notes):
                            st.divider()

        if history and st.session_state.chat_drawer_open:
            with st.container(height=300):
                for index, row in enumerate(history):
                    st.markdown(f"**你：** {row['ask']}")
                    body, brief = study_engine.split_chart_answer(row["answer"])
                    if body:
                        st.write(body)
                    if st.session_state.get("enable_chart_ui", False):
                        with st.expander("圖形描述", expanded=False):
                            if brief:
                                st.markdown(f"**{study_engine.CHART_BRIEF_MARKER}**")
                                st.write(brief)
                            else:
                                st.caption("此回覆沒有【圖表描述】；仍可依問答結論生成輔助圖。")
                            chart_key = chart_cache_key(cid, row["ask"], row["answer"])
                            chart = st.session_state.chart_cache.get(chart_key) or {}
                            has_code = bool(chart.get("code"))
                            has_error = bool(chart.get("error"))
                            if has_error:
                                st.caption(f"圖表生成失敗：{chart['error']}")
                            if has_code and not has_error:
                                render_chart_result(chart)
                                has_error = bool(chart.get("error"))
                            if has_code and not chart.get("error"):
                                tweak = st.text_input(
                                    "微調說明",
                                    key=f"tweak-{cid}-{index}",
                                    placeholder="例如：把 ATC 加上去／曲線斜率區分清楚",
                                )
                                fix_left, fix_right = st.columns(2)
                                if fix_left.button("🔄 修正重畫", key=f"rechart-{cid}-{index}"):
                                    revise_chart(chapter, row["ask"], row["answer"], tweak.strip())
                                    st.rerun()
                                if fix_right.button("🔄 重新生成圖表", key=f"regen-{cid}-{index}"):
                                    build_chart(chapter, row["ask"], row["answer"], force=True)
                                    st.rerun()
                            else:
                                label = "🔄 重新生成圖表" if has_error else "📊 生成輔助圖表"
                                if st.button(label, key=f"chart-{cid}-{index}"):
                                    build_chart(chapter, row["ask"], row["answer"], force=bool(has_error))
                                    st.rerun()
                    if st.button("★ 存為重點筆記", key=f"note-{cid}-{index}"):
                        save_note(
                            f"問：{row['ask']}\n\n{row['answer']}",
                            cid,
                            chapter.get("title", ""),
                        )
                        st.rerun()
                    if index + 1 < len(history):
                        st.divider()

        if st.session_state.study_error:
            st.error(st.session_state.study_error)

        prompt = st.chat_input(
            f"問 DeepSeek（{chapter['title']}）：可直接反白複製內容貼上來問…",
            key=f"chat-input-{cid}",
        )
        if prompt and prompt.strip():
            st.session_state.notes_drawer_open = False
            ask_chapter(book, chapter, prompt.strip())
            st.rerun()

        if not api_key():
            st.caption("提示：展開左側 DeepSeek 側欄填 API 金鑰（或於 Secrets 設定）即可開始提問。")


# --- Tabs ---

def tab_reader(book: dict) -> None:
    chapters = book["chapters"]
    chap_map = {c["id"]: c for c in chapters}
    chap_ids = [c["id"] for c in chapters]

    pending_chap = st.session_state.pop("pending_chapter", None)
    if pending_chap in chap_map:
        st.session_state.reader_chapter = pending_chap
    elif st.session_state.get("reader_chapter") not in chap_map:
        st.session_state.reader_chapter = chap_ids[0]

    selected_chap_id = st.selectbox(
        "選擇章節",
        chap_ids,
        format_func=lambda cid: (
            f"{chap_map[cid]['index']}. {chap_map[cid]['title']} "
            f"（p.{chap_map[cid]['start_page']}–{chap_map[cid]['end_page']}，共 "
            f"{chap_map[cid]['end_page'] - chap_map[cid]['start_page'] + 1} 頁）"
        ),
        key="reader_chapter",
    )
    chapter = chap_map[selected_chap_id]

    if not study_loader.pdf_available():
        st.error("找不到 data/CFA_L1_Study_Book_FINAL_2026.pdf。")
        return

    zoom = float(st.session_state.get("pdf_zoom", 2.4))
    width_px = int(st.session_state.get("pdf_width_px", 1250))
    start_p = int(chapter["start_page"])
    end_p = int(chapter["end_page"])
    margin_trim = cached_chapter_margin(start_p, end_p)

    # Render the entire chapter continuously in one scrollable page (original layout + selectable text).
    for page_num in range(start_p, end_p + 1):
        page_html, est_height = cached_page_selectable(page_num, zoom, width_px, margin_trim)
        components.html(page_html, height=est_height, scrolling=False)

    # Sticky DeepSeek chat dock follows along at the bottom of the viewport.
    render_sticky_chat(book, chapter)


def tab_search(book: dict) -> None:
    st.subheader("全書關鍵字搜尋")
    st.caption("支援英文術語或中文關鍵字（例如 Convexity、Harmonic Mean、GIPS、存續期間、內線）。")
    query = st.text_input("搜尋關鍵字", placeholder="輸入關鍵字按 Enter…", key="book_search_query")
    if not query.strip():
        return
    hits = study_loader.search_pages(book, query.strip())
    if not hits:
        st.info("全書 189 頁中沒有找到符合的段落。")
        return
    st.caption(f"找到 {len(hits)} 筆相符頁面（最多顯示 40 筆）：")
    for idx, hit in enumerate(hits):
        left, right = st.columns([4.5, 1.1], vertical_alignment="center")
        with left:
            st.markdown(f"**p.{hit['page']}** — {hit['chapter_title']} › {hit['section_title']}")
            st.caption(hit["snippet"])
        with right:
            if hit.get("chapter_id") and st.button("跳到這章", key=f"hit-{hit['page']}-{idx}", width="stretch"):
                st.session_state.pending_chapter = hit["chapter_id"]
                st.session_state.jump_notice = (
                    f"已切到 {hit['chapter_title']}（該段在第 {hit['page']} 頁），請點「📖 講義閱讀」查看。"
                )
                st.rerun()


def tab_notes(book: dict) -> None:
    st.subheader("重點筆記與備份")
    st.caption(
        "提醒：Streamlit Cloud 主機重啟或休眠喚醒後會清空伺服器暫存檔；想長期保存請定期按下方「匯出筆記 Markdown」或「匯出完整紀錄 JSON」下載到電腦。"
    )
    notes = record().get("notes") or []
    chapters = ["全部"] + [c["title"] for c in book["chapters"]]
    picked = st.selectbox("依科目篩選", chapters, key="notes_filter")
    filtered = [n for n in notes if picked == "全部" or n.get("chapter_title") == picked]

    with st.expander("手動新增一則筆記", expanded=False):
        chap_choice = st.selectbox("所屬科目", [c["title"] for c in book["chapters"]], key="manual_note_chap")
        chap_id_map = {c["title"]: c["id"] for c in book["chapters"]}
        body = st.text_area("筆記內容", height=100, key="manual_note_body")
        if st.button("加入筆記") and body.strip():
            save_note(body.strip(), chap_id_map.get(chap_choice, ""), chap_choice)
            st.rerun()

    if not filtered:
        st.info("目前還沒有筆記。問完 DeepSeek 後按「★ 存為重點筆記」就會出現在這裡。")
    else:
        for idx, note in enumerate(filtered):
            st.markdown(f"**{note.get('chapter_title', '')}**")
            st.write(note.get("content") or "")
            c1, c2 = st.columns([1.2, 4])
            if note.get("chapter_id") and c1.button("回到這章", key=f"note-go-{idx}"):
                st.session_state.pending_chapter = note["chapter_id"]
                st.session_state.jump_notice = (
                    f"已切到 {note.get('chapter_title', '')}，請點「📖 講義閱讀」查看。"
                )
                st.rerun()
            if c2.button("刪除這則", key=f"note-del-{idx}"):
                record()["notes"] = [n for n in notes if n.get("note_id") != note.get("note_id")]
                persist()
                st.rerun()
            st.divider()

    col_md, col_json = st.columns(2)
    col_md.download_button(
        "匯出筆記 Markdown",
        data=study_engine.notes_markdown(notes).encode("utf-8"),
        file_name="cfa_study_notes.md",
        mime="text/markdown",
        width="stretch",
    )
    col_json.download_button(
        "匯出完整紀錄 JSON",
        data=json.dumps(record(), ensure_ascii=False, indent=2).encode("utf-8"),
        file_name="cfa_study_notes.json",
        mime="application/json",
        width="stretch",
    )

    uploaded = st.file_uploader("匯入紀錄 JSON", type=["json"], key="notes_import")
    if uploaded is not None and st.button("覆蓋目前筆記紀錄"):
        try:
            loaded = json.loads(uploaded.getvalue().decode("utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("notes"), list):
                st.session_state.study_record = loaded
                persist()
                st.success("已匯入筆記紀錄。")
                st.rerun()
            else:
                st.error("檔案格式不符。")
        except Exception as exc:
            st.error(f"匯入失敗：{exc}")


def main() -> None:
    st.set_page_config(
        page_title="CFA LEVEL 1 STUDY BOOK",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    init()
    inject_ui_chrome()
    if not password_gate():
        return
    book = cached_book()
    sidebar()
    notice = st.session_state.pop("jump_notice", "")
    if notice:
        st.toast(notice)
    notes_count = len(record().get("notes") or [])
    memo_tab_label = f"📝 重點筆記（{notes_count}）" if notes_count else "📝 重點筆記"
    tab_read, tab_find, tab_memo = st.tabs(("📖 講義閱讀", "🔎 全書搜尋", memo_tab_label))
    with tab_read:
        tab_reader(book)
    with tab_find:
        tab_search(book)
    with tab_memo:
        tab_notes(book)


if __name__ == "__main__":
    main()
