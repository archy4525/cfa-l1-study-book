# CFA Level I Study Book (Streamlit + DeepSeek)

獨立的 CFA Level I 講義閱讀與隨身助教 App，來源為 `data/CFA_L1_Study_Book_FINAL_2026.pdf`（189 頁、10 科 92 節＋術語對照；非 CFA Institute 官方出版物）。

## 功能
- **分章連續閱讀（原書高解析頁圖＋透明可選字層）**：完整保留原書公式、表格與色塊，同時支援直接反白複製貼上發問
- **底部跟隨 DeepSeek 問答列**：捲動頁面時固定停在視窗下方，自動依問題關鍵字或頁碼帶入本章相關內容，並內建「圖形描述」CFA 輔助製圖
- **全書關鍵字搜尋**：支援中英文搜尋，一鍵切換到對應章節
- **重點筆記與匯出**：可收藏 AI 回覆與手動筆記，支援 Markdown / JSON 匯出與匯入

## 本機執行
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 部署到 Streamlit Community Cloud
1. 連線此 GitHub Repository，主程式選 `app.py`。
2. 在 **App Settings → Secrets** 填入：
```toml
DEEPSEEK_API_KEY = "sk-你的金鑰"
APP_PASSWORD = ""
```
