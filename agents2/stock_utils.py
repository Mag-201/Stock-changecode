# stock_utils.py  ← 你的第二个 agent 用的
import re
import yfinance as yf

TICKER_RE = re.compile(r"\b[A-Z]{1,5}\b")

def extract_stock_symbols(text: str):
    """
    修正版：仅在明显有金融/命令意图时提取 ticker，避免把普通英文大写词当作股票代码。
    """
    raw = (text or "")
    lower = raw.lower().strip()

    # 只在命令前缀或包含金融相关关键词时提取
    intent_keys = (
        "quote", "price", "compare", "vs", "news",
        "headline", "headlines", "update",
        "analyze", "analysis", "worth", "buy", "sell", "hold",
        "trend", "technical", "technicals", "signal",
        "报价", "价格", "对比", "比较", "新闻", "头条", "消息", "资讯", "分析", "趋势"
    )
    if not (lower.startswith(("/", "$")) or any(k in lower for k in intent_keys)):
        return []

    candidates = list(dict.fromkeys(TICKER_RE.findall(raw.upper())))  # 保序去重

    blacklist = {
        "HTTP", "HTTPS", "USA", "AND", "THE", "NEWS", "PRICE", "STOCK",
        "WORDS", "SAY", "IN", "HI", "NOW", "TODAY", "COMPARE", "VS"
    }

    out = [c for c in candidates if c not in blacklist and c.isalpha() and 1 <= len(c) <= 5]

    # 如果不是明确命令但匹配太多，判为噪声
    if len(out) >= 5 and not lower.startswith(("/", "$")):
        return []

    return out

def get_stock_price(symbol: str) -> str:
    """获取股票价格"""
    try:
        print(f"[DEBUG] Fetching price for {symbol}")
        t = yf.Ticker(symbol)
        price = getattr(t, "fast_info", {}).get("last_price")
        if price is None:
            hist = t.history(period="1d")
            price = float(hist["Close"].iloc[-1]) if len(hist) else None
        return f"{symbol} 当前价格: ${price:.2f}" if price is not None else f"{symbol} 当前价格: N/A"
    except Exception as e:
        return f"{symbol} 查询失败: {e}"
