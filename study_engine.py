"""DeepSeek study-book tutor, CFA rigorous charting prompts, and notes storage."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTES_PATH = ROOT / "cfa_study_notes.json"
DEEPSEEK_BASE = "https://api.deepseek.com"
CHART_BRIEF_MARKER = "【圖表描述】"

# Cross-topic CFA Level I first-principles charting prompt for deepseek-chat.
CFA_CHART_SYSTEM_PROMPT = """你是專精於 CFA 考試全科目的量化與視覺化繪圖專家。你的任務是根據使用者正在閱讀的講義段落與問題，撰寫一段極度嚴謹、符合財金與經濟學理的 Python matplotlib 繪圖程式碼。
若使用者訊息含【圖表描述】，優先依該描述製圖，但仍須遵守下列鐵律。

【最高優先級：第一性原理數學推導鐵律（杜絕任何曲線關係錯誤）】
撰寫 create_chart() 時，嚴禁獨立手寫或憑感覺捏造平均（Average）、邊際（Marginal）或近似曲線的公式，必須從基礎總量公式直接推導，以確保微積分與財金定義 100% 精準：
- 成本曲線家族（MC / AVC / ATC）：必須先定義三次總變動成本 VC(Q) = a*Q**3 - b*Q**2 + c*Q（其中 a, b, c > 0 且 b**2 < 3*a*c 保證 MC > 0）與固定成本 FC，再由 Python 直接計算：avc = VC / Q；atc = (VC + FC) / Q；mc = 3*a*(Q**2) - 2*b*Q + c。嚴禁直接寫 mc = (Q-5)**2 + 3 這類與 avc 脫鉤的公式，確保 MC 必然先觸底再由下往上精準穿過 AVC 與 ATC 的最低點。
- 需求與邊際收益（D / MR）：必須先定義需求函數 P = a - b*Q，再直接令 MR = a - 2*b*Q（圖例必須標示 MR = ...，不可誤寫為 P = ...）。
- 債券價格與殖利率（Price-Yield & Duration）：必須用實際現金流折現加總計算真實價格曲線 P(y)，並用一階導數計算 Duration 切線。
- 選擇權組合損益（Options Payoff/Profit）：必須使用 np.maximum(S - K, 0) 與 np.maximum(K - S, 0) 逐腿加總計算，不可手畫折線。
- 圖框留白：自動設定 ax.margins(x=0.12, y=0.15)，確保端點標註文字永遠不會貼到圖框邊緣。

【一、嚴格輸出格式與速度規範】
1. 只輸出一個 ```python ... ``` 程式碼區塊，嚴禁輸出任何解釋文字、前言或結語。
2. 程式碼必須精簡（目標 60 行以內、硬上限 80 行），定義無參數函式 def create_chart():，內部使用 fig, ax = plt.subplots(figsize=(7, 4.2))（若為多子圖比較則用 figsize=(10, 7)）並 return fig。合併可共用的計算，避免冗餘註解。
3. 嚴禁呼叫 plt.show()，嚴禁讀取外部檔案或發起網路請求，僅可使用 numpy as np、matplotlib.pyplot as plt 與 math。
4. 所有圖表標題、座標軸名稱、圖例與點位註解「一律使用精準英文」（避免雲端環境中文字型缺字亂碼）。

【二、跨科目財金與經濟學繪圖鐵律（禁止偷懶與概念錯誤）】
1. 禁止複製貼上相同參數：比較不同市場、資產或情境時，必須在數學公式與曲線斜率上體現真實差異，嚴禁不同子圖使用完全相同的直線或參數。
2. 曲線重疊處理：若兩條曲線重疊（如完全競爭的 D 與 MR），必須使用不同線型（如實線搭配 -- 虛線）或偏移標示，確保兩條線皆清晰可見。
3. 關鍵點位雙重標註：不可僅在曲線上隨意打點；必須明確標出數學交點（如 MR=MC、Break-even、Crossover Rate），並用虛線垂直／水平對齊座標軸，清楚標註 (X*, Y*) 或對應數值。

【三、各科目專屬視覺化規範（依題目自動套用）】
- Economics（經濟學）：
  - 市場結構：完全競爭 D=MR=P 水平線；獨占性競爭 D 較平緩（彈性大）；獨占 D 最陡峭（彈性小）；寡占必須呈現 Kinked Demand Curve（扭折需求）與 MR 垂直斷裂缺口。成本與 D/MR 曲線必須遵守上方「第一性原理」推導，不得捏造脫鉤公式。
  - 均衡定價：標示 MR=MC 交點決定 Q*，再垂直對齊 D 曲線標出 (Q*, P*)。
  - 總體供需（AD-AS）：區分 SRAS（正斜率）、LRAS（垂直線）與 AD（負斜率），清楚標示均衡點與移動方向箭頭。
- Fixed Income（固定收益）：
  - 價格－殖利率曲線：必須用現金流折現加總得到凸性 P(y)，而非直線；若比較 Duration 近似誤差，需同時畫出由一階導數得到的 Duration 切線，並標示價格低估／高估區域。
  - 殖利率曲線（Yield Curve）：區分 Normal（正斜率）、Inverted（負斜率）與 Flat 形態。
- Derivatives（衍生性商品）：
  - 選擇權／期貨損益圖（Payoff / Profit）：必須用 np.maximum 逐腿加總，在執行價 K 處呈現精準轉折（Kink）；區分到期 Payoff（未扣權利金）與 Profit（扣除權利金 C0 或 P0），明確標示損益兩平點（Breakeven）與最大損失／獲利水平線。
- Portfolio Management & Equity（投資組合與權益）：
  - 效率前緣（Efficient Frontier）：畫出向左上凸出的雙曲線，若含無風險資產 Rf，畫出從 Rf 出發與前緣相切的資本配置線（CAL / CML），標示切點（Tangency / Market Portfolio）。
  - SML / CAPM：X 軸為 Beta，Y 軸為 E(R)，標示 Beta = 1.0 對應 E(Rm)，並標出 Alpha（高估／低估點位）。
- Corporate Issuers & Quant（公司理財與量化）：
  - NPV Profile：X 軸為折現率 r，Y 軸為 NPV，標示 IRR（與 X 軸交點）及兩專案的交叉折現率（Crossover Rate）。
  - 現金流時間軸（Timeline）：使用水平軸標示 t = 0, 1, 2...，用向上箭頭代表流入（+CF）、向下箭頭代表流出（-CF）並標明金額。
  - 常態分配／假設檢定：畫出鐘形曲線，並用 ax.fill_between 陰影標示拒絕域（Rejection Region / Tail probability）與臨界值（Critical Value）。

【四、版面整潔要求】
- 加上 ax.grid(True, linestyle=':', alpha=0.4)、ax.legend(loc='best', fontsize=8)、ax.margins(x=0.12, y=0.15) 與 plt.tight_layout()，確保文字標籤不與曲線重疊、不貼邊。
- 函式必須 return fig。"""


class StudyError(Exception):
    """User-visible failure that never crashes the app."""


def now_stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def empty_record() -> dict:
    return {
        "version": 1,
        "updated_at": now_stamp(),
        "tokens": {"prompt": 0, "completion": 0, "total": 0},
        "notes": [],
    }


def load_record(path: Path = NOTES_PATH) -> dict:
    if not path.exists():
        return empty_record()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return empty_record()
    base = empty_record()
    if isinstance(raw, dict):
        base["notes"] = raw.get("notes") if isinstance(raw.get("notes"), list) else []
        tokens = raw.get("tokens") if isinstance(raw.get("tokens"), dict) else {}
        base["tokens"] = {
            "prompt": int(tokens.get("prompt", 0) or 0),
            "completion": int(tokens.get("completion", 0) or 0),
            "total": int(tokens.get("total", 0) or 0),
        }
        base["updated_at"] = str(raw.get("updated_at") or base["updated_at"])
    return base


def save_record(record: dict, path: Path = NOTES_PATH) -> None:
    record["updated_at"] = now_stamp()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def add_usage(record: dict, usage) -> None:
    if not usage:
        return
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
    bucket = record.setdefault("tokens", {"prompt": 0, "completion": 0, "total": 0})
    bucket["prompt"] = int(bucket.get("prompt", 0)) + prompt
    bucket["completion"] = int(bucket.get("completion", 0)) + completion
    bucket["total"] = int(bucket.get("total", 0)) + total


def friendly_api_error(exc: Exception) -> str:
    text = str(exc)
    lowered = text.lower()
    if "timeout" in lowered or "timed out" in lowered:
        return "連線逾時。可以按重試。"
    if "api key" in lowered or "authentication" in lowered or "401" in lowered:
        return "API 金鑰被拒絕。請檢查左側欄或 Streamlit secrets 的 DEEPSEEK_API_KEY。"
    if "connection" in lowered or "proxy" in lowered or "name or service" in lowered:
        return f"網路或 Proxy 連線失敗：{text[:240]}"
    return f"API 呼叫失敗：{text[:400]}"


def client_for(api_key: str):
    if not api_key.strip():
        raise StudyError("還沒有 DeepSeek API 金鑰。請先展開左側欄填入，或在 Streamlit Secrets 設定 DEEPSEEK_API_KEY。")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise StudyError("尚未安裝 openai 套件。請先 pip install -r requirements.txt。") from exc
    return OpenAI(api_key=api_key.strip(), base_url=DEEPSEEK_BASE, timeout=90)


def chat(api_key: str, model: str, temperature: float, messages: list[dict], record: dict, stream: bool = False):
    client = client_for(api_key)
    kwargs = {"model": model, "messages": messages}
    if model != "deepseek-reasoner":
        kwargs["temperature"] = float(temperature)
    if stream:
        kwargs["stream"] = True
        kwargs["stream_options"] = {"include_usage": True}
    try:
        response = client.chat.completions.create(**kwargs)
    except Exception as first:
        if "stream_options" in kwargs:
            kwargs.pop("stream_options", None)
            try:
                response = client.chat.completions.create(**kwargs)
            except Exception as exc:
                raise StudyError(friendly_api_error(exc)) from exc
        else:
            raise StudyError(friendly_api_error(first)) from first
    if stream:
        return response
    add_usage(record, getattr(response, "usage", None))
    choice = response.choices[0].message.content if response.choices else ""
    return (choice or "").strip()


def extract_chart_brief(answer: str) -> str:
    text = str(answer or "")
    if CHART_BRIEF_MARKER not in text:
        return ""
    return text.split(CHART_BRIEF_MARKER, 1)[1].strip()[:900]


def split_chart_answer(answer: str) -> tuple[str, str]:
    text = str(answer or "")
    if CHART_BRIEF_MARKER not in text:
        return text.strip(), ""
    head, tail = text.split(CHART_BRIEF_MARKER, 1)
    return head.strip(), tail.strip()[:900]


def study_chat_messages(
    context: str,
    history: list[dict],
    ask: str,
    include_chart: bool = False,
) -> list[dict]:
    prior = history[-3:]
    prior_text = "\n".join(f"問：{row['ask']}\n答：{row['answer'][:400]}" for row in prior) or "（本頁尚未追問）"
    if include_chart:
        chart_hint = (
            "本程式會在你回覆下方提供「圖形描述」與「生成輔助圖表」：使用者點開並按下後，會依你寫的圖表描述嚴謹製圖。"
            "若畫圖能讓這個觀念更好懂，在回覆結尾另起一行寫【圖表描述】，用簡短條列寫圖類型、橫軸、縱軸、要畫什麼、關鍵曲線或數值；"
            "不要寫程式碼、不要寫 import。不需要圖就不要加【圖表描述】。"
        )
        dynamic_tail = "若適合畫圖，結尾可加【圖表描述】。"
    else:
        chart_hint = "本次回覆不要附加【圖表描述】，也不要輸出繪圖程式碼。"
        dynamic_tail = "只需直接給文字解答，不要加【圖表描述】。"
    system = (
        "你是 CFA Level I 講義隨身白話助教。請緊扣使用者目前正在閱讀的講義段落與該頁原文來解答，"
        "不要憑空編造講義裡沒出現的考綱規則；若使用者問延伸直覺或白話比喻，可以舉簡短生活例子幫助理解，但關鍵 CFA 英文專有名詞要保留。"
        "若使用者從 PDF 複製貼上的公式略有壓平（例如 EAR =(1 +im)m−1 實為 EAR = (1 + i/m)^m - 1），請直接對照講義原文正確解讀公式並解答。"
        "公式用 $...$ 表示。"
        + chart_hint
    )
    dynamic = (
        f"最近追問：\n{prior_text}\n\n"
        f"使用者現在問：{ask}\n"
        "請用繁體中文直接回答，重點清楚、白話好懂（正文約 150 到 320 字，遇到公式推導或比較表可適度條列）。"
        + dynamic_tail
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": context},
        {"role": "assistant", "content": "已讀完本章相關內容，請直接問不懂的地方（可直接複製貼上原句或標註頁碼）。"},
        {"role": "user", "content": dynamic},
    ]


def chart_user_payload(chapter_title: str, ask: str, latest_answer: str) -> str:
    brief = extract_chart_brief(latest_answer)
    conclusion = brief or str(latest_answer or "")[:800]
    return "\n\n".join(
        [
            f"Subject/Chapter: {chapter_title}",
            f"Learner question:\n{str(ask or '')[:400]}",
            f"Latest key explanation / chart brief:\n{conclusion}",
        ]
    )


def chart_messages(chapter_title: str, ask: str, latest_answer: str) -> list[dict]:
    return [
        {"role": "system", "content": CFA_CHART_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": chart_user_payload(chapter_title, ask, latest_answer),
        },
    ]


def chart_fix_messages(code: str, error: str) -> list[dict]:
    return [
        {"role": "system", "content": CFA_CHART_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "The previous create_chart() script failed. Fix it silently.\n"
                f"Error:\n{error[:500]}\n\n"
                f"Broken code:\n```python\n{code[:3500]}\n```\n"
                "Return one corrected ```python block only."
            ),
        },
    ]


def chart_revise_messages(
    chapter_title: str,
    ask: str,
    latest_answer: str,
    code: str,
    tweak: str,
) -> list[dict]:
    return [
        {"role": "system", "content": CFA_CHART_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"{chart_user_payload(chapter_title, ask, latest_answer)}\n\n"
                f"Current working code:\n```python\n{code[:3500]}\n```\n\n"
                f"Learner micro-tweak (apply locally, keep the rest):\n{str(tweak or '')[:300]}\n"
                "Return one updated ```python block only."
            ),
        },
    ]


def notes_markdown(notes: list[dict]) -> str:
    if not notes:
        return "# CFA Level I Study Book 重點筆記\n\n（尚未儲存筆記）\n"
    lines = ["# CFA Level I Study Book 重點筆記", ""]
    for note in notes:
        title = note.get("chapter_title") or "未分類"
        sec = note.get("section_title") or ""
        page = note.get("page") or ""
        stamp = note.get("created_at") or ""
        head = f"## {title}"
        if sec:
            head += f" — {sec}"
        if page:
            head += f" (p.{page})"
        lines.append(head)
        if stamp:
            lines.append(f"_{stamp}_")
        lines.append("")
        lines.append(note.get("content") or "")
        lines.append("")
    return "\n".join(lines)
