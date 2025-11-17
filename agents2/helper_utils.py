# agents2/helper_utils.py
import re
import math
import datetime as dt
from typing import Optional, List, Tuple

import yfinance as yf
import pandas as pd

def _fmt_usd(x):
    try:
        return f"${float(x):,.2f}"
    except:
        return str(x)

def _rsi(series: pd.Series, period: int = 14):
    if series is None or len(series) < period + 1:
        return None
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = -delta.clip(upper=0).rolling(period).mean()
    rs = gain / (loss.replace(0, float("nan")))
    rsi = 100 - (100 / (1 + rs))
    try:
        return float(rsi.iloc[-1])
    except:
        return None

def _tech_block(sym, t, last, hist: pd.DataFrame):
    """
    Return a list[str] with MA/RSI/1M return/position.
    Works with history() only; no fast_info dependency.
    """
    out = []
    if hist is None or hist.empty or "Close" not in hist:
        return out

    close = hist["Close"].dropna()

    sma20 = float(close.rolling(20).mean().iloc[-1]) if len(close) >= 20 else None
    sma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else None
    rsi14 = _rsi(close, 14)

    ret_1m = None
    if len(close) >= 21:
        base = float(close.iloc[-21])
        if base:
            px = last if last is not None else float(close.iloc[-1])
            ret_1m = (px / base - 1.0) * 100

    pos = None
    try:
        lo = float(close.min()); hi = float(close.max())
        px = last if last is not None else float(close.iloc[-1])
        if hi > lo:
            pos = (px - lo) / (hi - lo) * 100
    except Exception:
        pass

    if sma20 and sma50:
        cross = "bullish (20>50)" if sma20 > sma50 else "bearish (20<50)"
        out.append(f"• MA: SMA20={_fmt_usd(sma20)}, SMA50={_fmt_usd(sma50)}, {cross}")
    elif sma20:
        out.append(f"• MA: SMA20={_fmt_usd(sma20)} (insufficient data for SMA50)")
    if rsi14 is not None:
        zone = "overbought (>70)" if rsi14 >= 70 else "oversold (<30)" if rsi14 <= 30 else "neutral"
        out.append(f"• RSI14={rsi14:.1f} ({zone})")
    if ret_1m is not None:
        out.append(f"• 1M return: {ret_1m:+.2f}%")
    if pos is not None:
        out.append(f"• Window position: {pos:.1f}% (0%≈low, 100%≈high)")
    return out
# --- end patch ---

# ---------- intents ----------
NEWS_KEYS = ("news", "headline", "headlines", "update", "最新", "新闻", "头条", "消息", "资讯")
ANALYZE_KEYS = ("analyze", "analysis", "worth", "buy", "sell", "hold", "trend",
                "technical", "technicals", "signal", "指标", "分析", "值不值", "趋势", "买不买")
PRICE_KEYS = ("price", "quote", "current", "today", "now", "多少", "报价", "价格")
COMPARE_KEYS = ("compare", "vs", "对比", "比较")

TICKER_RE = re.compile(r"\b[A-Z]{1,5}\b")

def _extract_symbols(text: str) -> List[str]:
    """
    修正版：仅在明显是“金融/行情意图”时才提取股票代码，
    避免把普通英文大写词（如 SAY/HI/WORDS/IN）误判为 ticker。
    """
    raw = (text or "")
    lower = raw.lower().strip()

    # 只有在这些场景下才允许提取：命令前缀 / 或 $，或出现金融相关关键词
    intent_keys = (
        "quote", "price", "compare", "vs", "news",
        "headline", "headlines", "update",
        "analyze", "analysis", "worth", "buy", "sell", "hold",
        "trend", "technical", "technicals", "signal",
        "指标", "分析", "值不值", "趋势", "买不买", "报价", "价格", "对比", "比较",
        "新闻", "头条", "消息", "资讯"
    )
    is_fin_intent = lower.startswith(("/", "$")) or any(k in lower for k in intent_keys)
    if not is_fin_intent:
        return []

    # 提取候选（保持顺序去重）
    s = list(dict.fromkeys(TICKER_RE.findall(raw.upper())))

    # 黑名单：常见英文大写词 & 误触发词；你可以按需继续加
    blacklist = {
        "NEWS", "PRICE", "STOCK", "HTTP", "HTTPS", "USA",
        "THE", "AND", "VS", "COMPARE",
        "WORDS", "SAY", "IN", "HI", "NOW", "TODAY"
    }

    # 仅保留长度 1~5 的纯字母组合，排除黑名单
    out = [x for x in s if x not in blacklist and x.isalpha() and 1 <= len(x) <= 5]

    # 若提取数量过多且原文本不是明确命令，判为噪声（例如大段英文句子）
    if len(out) >= 5 and not lower.startswith(("/", "$")):
        return []

    return out


def _fmt_usd(x) -> str:
    try:
        return f"${float(x):,.2f}"
    except:
        return str(x)

def _want(text: str, keys: Tuple[str, ...]) -> bool:
    t = (text or "").lower()
    return any(k in t for k in keys)

# ---------- tech / metrics ----------
def _rsi(series: pd.Series, period: int = 14) -> Optional[float]:
    if series is None or len(series) < period + 1:
        return None
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = -delta.clip(upper=0).rolling(period).mean()
    rs = gain / (loss.replace(0, float("nan")))
    rsi = 100 - (100 / (1 + rs))
    val = rsi.iloc[-1]
    try:
        return float(val)
    except:
        return None

# --------- robust price fetch: history-only, no fast_info ----------
def _price_fast(t: yf.Ticker):
    """
    Robust price getter that avoids fast_info to bypass 'currentTradingPeriod' issues.
    Try intraday first, then daily history fallbacks.
    Returns (last, prev) or (None, None)
    """
    # Try multiple history configs in order
    for period, interval, prepost in [
        ("1d", "1m", True),    # most recent minute bar (includes pre/post)
        ("5d", "1d", False),   # last few daily closes
        ("2d", "1d", False),
    ]:
        try:
            hist = t.history(period=period, interval=interval, auto_adjust=False, prepost=prepost)
            if hist is not None and not hist.empty and "Close" in hist:
                close = hist["Close"].dropna()
                if len(close) >= 1:
                    last = float(close.iloc[-1])
                    prev = float(close.iloc[-2]) if len(close) >= 2 else None
                    return last, prev
        except Exception:
            continue
    return None, None


def price_block(sym: str) -> str:
    try:
        t = yf.Ticker(sym)
        last, prev = _price_fast(t)
        if last is None:
            return f"{sym}: price N/A"
        line = f"{sym}: ${last:,.2f}"
        if prev is not None and prev != 0:
            chg = last - prev
            chgp = chg / prev * 100
            arrow = "▲" if chg >= 0 else "▼"
            line += f" ({arrow} ${abs(chg):,.2f}, {chgp:+.2f}%)"
        return line
    except Exception as e:
        return f"{sym}: price failed ({e})"


def analyze_block(sym: str) -> str:
    try:
        t = yf.Ticker(sym)
        last, _ = _price_fast(t)

        # Prefer a longer window for indicators, with fallbacks
        hist = None
        for period in ["6mo", "3mo", "2mo"]:
            try:
                hist = t.history(period=period, interval="1d", auto_adjust=False)
                if hist is not None and not hist.empty:
                    break
            except Exception:
                continue

        if (hist is None or hist.empty) and last is None:
            return f"{sym}: insufficient data"

        lines = [f"{sym} analysis: ${last:,.2f}" if last is not None else f"{sym} analysis:"]

        if hist is not None and not hist.empty and "Close" in hist:
            close = hist["Close"].dropna()

            # --- MA & RSI with guards ---
            sma20 = float(close.rolling(20).mean().iloc[-1]) if len(close) >= 20 else None
            sma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else None

            # RSI helper
            def _rsi(series, period=14):
                if len(series) < period + 1:
                    return None
                delta = series.diff()
                gain = delta.clip(lower=0).rolling(period).mean()
                loss = -delta.clip(upper=0).rolling(period).mean()
                rs = gain / (loss.replace(0, float("nan")))
                rsi = 100 - (100 / (1 + rs))
                val = rsi.iloc[-1]
                try:
                    return float(val)
                except Exception:
                    return None

            rsi14 = _rsi(close, 14)

            # 1M return
            ret_1m = None
            if len(close) >= 21:
                base = float(close.iloc[-21])
                if base:
                    px = last if last is not None else float(close.iloc[-1])
                    ret_1m = (px / base - 1.0) * 100

            # 52w range (use history window if fast_info is unreliable)
            pos = None
            try:
                lo = float(close.min())
                hi = float(close.max())
                px = last if last is not None else float(close.iloc[-1])
                if hi > lo:
                    pos = (px - lo) / (hi - lo) * 100
            except Exception:
                pass

            # Format lines
            if sma20 and sma50:
                cross = "bullish (20>50)" if sma20 > sma50 else "bearish (20<50)"
                lines.append(f"• MA: SMA20=${sma20:,.2f}, SMA50=${sma50:,.2f}, {cross}")
            elif sma20:
                lines.append(f"• MA: SMA20=${sma20:,.2f} (insufficient data for SMA50)")
            if rsi14 is not None:
                zone = "overbought (>70)" if rsi14 >= 70 else "oversold (<30)" if rsi14 <= 30 else "neutral"
                lines.append(f"• RSI14={rsi14:.1f} ({zone})")
            if ret_1m is not None:
                lines.append(f"• 1M return: {ret_1m:+.2f}%")
            if pos is not None:
                lines.append(f"• Window position: {pos:.1f}% (0%≈low, 100%≈high)")
        else:
            # No history, but we had last
            if last is not None:
                lines.append("• (no history available for indicators)")

        # Lightweight valuation hints via fast_info are skipped to avoid errors
        # Optionally, you can add them back with try/except if needed.

        # Quick view
        try:
            rsi_flag = "overbought" if any("overbought" in x for x in lines) else \
                       "oversold" if any("oversold" in x for x in lines) else "neutral"
            ma_flag = "bullish" if any("bullish" in x for x in lines) else \
                      "bearish" if any("bearish" in x for x in lines) else "neutral"
            lines.append(f"• Quick view: MA={ma_flag}, RSI={rsi_flag} (not financial advice)")
        except Exception:
            pass

        return "\n".join(lines)
    except Exception as e:
        return f"{sym}: analysis failed ({e})"


def _valuation_block(t: yf.Ticker) -> List[str]:
    out = []
    fi = getattr(t, "fast_info", None)
    if not fi:
        return out
    # Available fast_info fields vary across tickers
    mc = getattr(fi, "market_cap", None)
    pe = getattr(fi, "pe_ratio", None)
    dy = getattr(fi, "dividend_yield", None)
    if mc:
        out.append(f"• Market cap: {mc:,.0f}")
    if pe:
        out.append(f"• PE: {pe:.1f} (rough guide)")
    if dy:
        out.append(f"• Dividend yield: {dy:.2f}%")
    return out

def _earnings_hint(t: yf.Ticker) -> Optional[str]:
    try:
        df = t.get_earnings_dates(limit=1)
        if isinstance(df, pd.DataFrame) and not df.empty:
            # yfinance may return timezone-aware timestamps
            ts = df.index[-1]
            if hasattr(ts, "to_pydatetime"):
                ts = ts.to_pydatetime()
            if isinstance(ts, (dt.datetime,)):
                return f"• Recent/next earnings: {ts.strftime('%Y-%m-%d')}"
    except Exception:
        pass
    return None

# ---------- features ----------
def price_block(sym: str) -> str:
    try:
        t = yf.Ticker(sym)
        last, prev = _price_fast(t)
        if last is None:
            return f"{sym}: price N/A"
        line = f"{sym}: {_fmt_usd(last)}"
        if prev is not None:
            chg = last - prev
            chgp = chg / prev * 100 if prev else 0
            arrow = "▲" if chg >= 0 else "▼"
            line += f" ({arrow} {_fmt_usd(chg)}, {chgp:+.2f}%)"
        return line
    except Exception as e:
        return f"{sym}: price failed ({e})"

def news_block(sym: str, limit: int = 5) -> str:
    try:
        t = yf.Ticker(sym)
        items = t.news or []
        if not items:
            return f"{sym} news: (none)"
        out = [f"{sym} news:"]
        for it in items[:limit]:
            title = it.get("title") or "(no title)"
            pub = it.get("publisher") or ""
            ts = it.get("providerPublishTime")
            when = dt.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d %H:%M UTC") if ts else ""
            meta = " — " + " ".join(x for x in [pub, when] if x).strip()
            out.append((f"• {title}{meta}").strip())
        return "\n".join(out)
    except Exception as e:
        return f"{sym}: news failed ({e})"

def analyze_block(sym: str) -> str:
    try:
        t = yf.Ticker(sym)
        last, _ = _price_fast(t)
        hist = t.history(period="6mo", interval="1d", auto_adjust=False)
        if last is None and (hist is None or hist.empty):
            return f"{sym}: insufficient data"

        if hist is None or hist.empty:
            # fallback: minimal
            return f"{sym} analysis: price {_fmt_usd(last)} (no history)"

        lines = [f"{sym} analysis: {_fmt_usd(last)}" if last is not None else f"{sym} analysis:"]
        lines.extend(_tech_block(sym, t, last if last is not None else float(hist['Close'].iloc[-1]), hist))
        val = _valuation_block(t)
        if val:
            lines.extend(val)
        eh = _earnings_hint(t)
        if eh:
            lines.append(eh)
        # Optional lightweight verdict
        verdict = ""
        try:
            # Simple heuristic: RSI & MA cross
            rsi_flag = "overbought" if any("overbought" in x for x in lines) else "oversold" if any("oversold" in x for x in lines) else "neutral"
            ma_flag = "bullish" if any("bullish" in x for x in lines) else "bearish" if any("bearish" in x for x in lines) else "neutral"
            verdict = f"• Quick view: MA={ma_flag}, RSI={rsi_flag} (not financial advice)"
        except:
            pass
        if verdict:
            lines.append(verdict)
        return "\n".join(lines)
    except Exception as e:
        return f"{sym}: analysis failed ({e})"

def compare_block(symbols: List[str]) -> str:
    outs = []
    for s in symbols:
        p = price_block(s)
        a = analyze_block(s)
        outs.append(p + "\n" + a)
    return "\n\n".join(outs)

# ---------- main router for helper ----------
def handle_finance(prompt: str) -> Optional[str]:
    # --- hard guard to avoid hijacking /query ---
    text0 = (prompt or "").strip()
    low0 = text0.lower()
    if low0.startswith("/query") or low0.startswith("/ask"):
        # 去掉命令头看看“剩下的文字”有没有金融意图；没有就不要拦截，交给 Claude
        body = text0.split(" ", 1)[1] if " " in text0 else ""
        lowb = body.lower()
        finance_intent = (
            "quote","price","compare","vs","news","headline","headlines","update",
            "analyze","analysis","worth","buy","sell","hold","trend",
            "technical","technicals","signal","报价","价格","对比","比较","新闻","头条","消息","资讯","分析","趋势"
        )
        if not any(k in lowb for k in finance_intent) and not lowb.strip().startswith(("$", "/quote", "/news", "/compare")):
            return None
        # 有金融意图就把 text 替换为去掉命令头的 body 继续走原逻辑
        text = body
    else:
        text = text0
        
    # ----- 下面保留你原有的逻辑 -----
    lower = text.lower()
    syms = _extract_symbols(text)
    ...

    """
    English-friendly. Examples:
      - "TSLA news", "news: AAPL", "/news NVDA"
      - "Analyze MSFT", "Is AAPL worth buying?", "TSLA trend analysis"
      - "AAPL price", "quote TSLA"
      - "Compare AAPL vs MSFT"
    """
    text = (prompt or "").strip()
    lower = text.lower()

    syms = _extract_symbols(text)
    if not syms:
        return None

    want_news = _want(lower, NEWS_KEYS)
    want_analyze = _want(lower, ANALYZE_KEYS)
    want_price = _want(lower, PRICE_KEYS)
    want_compare = _want(lower, COMPARE_KEYS) or (" vs " in lower)

    if want_compare and len(syms) >= 2:
        return compare_block(syms[:4])  # cap 4

    outs = []
    for s in syms:
        if want_news and not (want_price or want_analyze):
            outs.append(news_block(s, limit=5))
        elif want_analyze and not (want_price or want_news):
            outs.append(analyze_block(s))
        elif want_price and not (want_news or want_analyze):
            outs.append(price_block(s))
        else:
            # mixed or unclear → price + analysis + 2 news
            outs.append(price_block(s))
            outs.append(analyze_block(s))
            outs.append(news_block(s, limit=2))
    return "\n\n".join(outs)
