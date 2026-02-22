"""
Arrissa MT5 MCP Server — exposes MetaTrader 5 APIs as MCP tools.

This is a SEPARATE MCP server from the TradeLocker one (mcp_server.py).
MT5 data comes from the MetaTrader 5 EA bridge (file-queue system).

Copyright (c) 2026 Arrissa Pty Ltd
https://arrissadata.com · https://arrissa.trade · https://arrissacapital.com
Author: @davidrichchild · https://github.com/vestorfinance
See LICENSE for attribution requirements.

Run locally (stdio):   python mt5_mcp_server.py
Run remotely (SSE):    python mt5_mcp_server.py --sse [--host 0.0.0.0] [--port 5003]

Transport: stdio (for Claude Desktop, Cursor, VS Code, etc.)
           sse  (for remote connections — VS Code, Cursor, etc. connect via URL)

Environment variables (all optional — set via MCP client config):
  ARRISSA_API_URL       — Flask API base URL (default: http://localhost:5001)
  ARRISSA_API_KEY       — Default API key (so the AI never has to ask)
  MT5_MCP_TRANSPORT     — "stdio" or "sse" (default: stdio, overridden by --sse flag)
  MT5_MCP_HOST          — SSE bind host (default: 0.0.0.0)
  MT5_MCP_PORT          — SSE bind port (default: 5003)
"""

import os
import json
import base64
import logging
from typing import Any

import requests
from mcp.server.fastmcp import FastMCP

# ─── Configuration ───────────────────────────────────────────────────────────

API_BASE = os.environ.get("ARRISSA_API_URL", "http://localhost:5001").rstrip("/")
DEFAULT_API_KEY = os.environ.get("ARRISSA_API_KEY", "")

log = logging.getLogger("arrissa-mt5-mcp")

mcp = FastMCP(
    "Arrissa MT5 Trading API",
    instructions=(
        "MetaTrader 5 (MT5) trading API via the Arrissa EA bridge. "
        "Provides market data with 30+ technical indicators, candlestick chart images, "
        "order management with filters, position management, trade history, "
        "and profit summaries — all from your MT5 terminal.\n\n"
        "IMPORTANT: api_key is pre-configured via environment variable — "
        "you do NOT need to ask the user for it, just omit it.\n\n"
        "NO ACCOUNT ID NEEDED: MT5 connects directly via the Expert Advisor (EA) "
        "running in your MetaTrader 5 terminal. There is no arrissa_account_id.\n\n"
        "SYMBOL NAMES ARE CASE-SENSITIVE: MT5 symbols may have special suffixes "
        "(e.g. 'BTCUSDz', 'EURUSDm'). Do NOT uppercase them — use the exact "
        "symbol name as it appears in your MT5 terminal.\n\n"
        "TIMEFRAMES: M1, M5, M15, M30, H1, H4, D1, W1, MN1\n\n"
        "RANGE TYPES: last-five-minutes, last-hour, last-6-hours, last-12-hours, "
        "last-48-hours, last-3-days, last-7-days, last-14-days, last-30-days, "
        "today, yesterday, this-week, last-week, this-month, last-month, "
        "last-3-months, last-6-months, this-year, last-12-months, future, "
        "or last-X-minutes (where X is 1-1440).\n\n"
        "TECHNICAL INDICATORS: The market data endpoint supports 30+ indicators "
        "passed as URL parameters — RSI, MACD, Bollinger Bands, ATR, Stochastic, "
        "Ichimoku, CCI, SAR, MFI, OBV, Alligator, Fractals, and more. "
        "Multiple MAs (EMA, SMA, SMMA, LWMA) can be added simultaneously.\n\n"
        "ORDER FILTERS: Get positions filtered by running/pending/closed, "
        "profit/loss, specific symbol, or order comment."
    ),
)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _get(endpoint: str, params: dict = None, headers: dict = None) -> dict:
    """Make a GET request to the Flask API and return JSON."""
    url = f"{API_BASE}{endpoint}"
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=120)
        # For binary responses (chart image)
        if resp.headers.get("content-type", "").startswith("image/"):
            return {"_image": True, "_data": resp.content, "_status": resp.status_code}
        return resp.json()
    except requests.exceptions.JSONDecodeError:
        return {"response": resp.text, "status_code": resp.status_code}
    except requests.exceptions.ConnectionError:
        return {"error": f"Cannot connect to Arrissa API at {API_BASE}. Is the Flask server running?"}
    except Exception as e:
        return {"error": str(e)}


def _fmt(data: Any) -> str:
    """Format response data as pretty JSON string."""
    if isinstance(data, dict) and data.get("_image"):
        return "[Chart image returned — see resource]"
    return json.dumps(data, indent=2, default=str)


def _key(api_key: str = "") -> str:
    """Resolve API key — use provided value or fall back to env default."""
    return api_key or DEFAULT_API_KEY


# ═══════════════════════════════════════════════════════════════════════════════
# MARKET DATA
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_get_market_data(
    api_key: str = "",
    symbol: str = "",
    timeframe: str = "",
    count: int = 0,
    rangeType: str = "",
    volume: bool = False,
    dataField: str = "",
    pretend_date: str = "",
    pretend_time: str = "",
) -> str:
    """
    Get OHLCV candlestick bars from MetaTrader 5 via the MT5 EA bridge.
    Data comes directly from your MT5 terminal — supports all MT5 symbols
    including those with special suffixes (e.g. BTCUSDz, EURUSDm).

    Use either count OR rangeType (not both).
    rangeType examples: last-7-days, last-hour, today, this-week, last-30-minutes, etc.

    NOTE: Symbol names are CASE-SENSITIVE — use exact MT5 symbol names.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        symbol: MT5 trading symbol — case-sensitive (e.g. "BTCUSDz", "EURUSDm", "XAUUSD")
        timeframe: Candle timeframe — M1, M5, M15, M30, H1, H4, D1, W1, MN1
        count: Number of bars to return (1-5000). Mutually exclusive with rangeType.
        rangeType: Time period — e.g. "last-7-days", "last-hour", "today", "last-30-minutes"
        volume: Include tick volume data in each bar
        dataField: Return only a single field as array — "open", "high", "low", "close", or "volume"
        pretend_date: Simulate a different date (YYYY-MM-DD) — for historical analysis
        pretend_time: Simulate a different time (HH:MM) — used with pretend_date
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "symbol": symbol.strip(),  # NOT uppercased — MT5 symbols are case-sensitive
        "timeframe": timeframe.strip().upper() if timeframe else "",
    }
    if count and count > 0:
        params["count"] = count
    if rangeType:
        params["rangeType"] = rangeType
    if volume:
        params["volume"] = "true"
    if dataField:
        params["dataField"] = dataField
    if pretend_date:
        params["pretend_date"] = pretend_date
    if pretend_time:
        params["pretend_time"] = pretend_time

    result = _get("/api/mt5/market-data-api", params=params)
    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# MARKET DATA WITH TECHNICAL INDICATORS
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_get_market_data_with_indicators(
    api_key: str = "",
    symbol: str = "",
    timeframe: str = "",
    count: int = 0,
    rangeType: str = "",
    volume: bool = False,
    dataField: str = "",
    # Moving Averages (up to 5 each)
    ma_1: str = "",
    ma_2: str = "",
    ma_3: str = "",
    ema_1: str = "",
    ema_2: str = "",
    ema_3: str = "",
    sma_1: str = "",
    sma_2: str = "",
    lwma_1: str = "",
    smma_1: str = "",
    # Oscillators
    rsi: str = "",
    stoch: str = "",
    cci: str = "",
    wpr: str = "",
    mfi: str = "",
    momentum: str = "",
    demarker: str = "",
    # Trend
    macd: str = "",
    sar: str = "",
    ichimoku: str = "",
    # Volatility
    bb: str = "",
    atr: str = "",
    envelopes: str = "",
    stddev: str = "",
    # Volume
    obv: str = "",
    # Bill Williams
    alligator: str = "",
    fractals: bool = False,
    ac: bool = False,
    ao: bool = False,
    pretend_date: str = "",
    pretend_time: str = "",
) -> str:
    """
    Get OHLCV candlestick bars from MT5 WITH technical indicators calculated by the EA.
    This is the advanced version of mt5_get_market_data — use it when the user wants
    indicators overlaid on their candle data.

    30+ indicators are supported. Pass them as parameters with their settings.

    MOVING AVERAGES — format: "type,period" or just "period" (defaults to SMA).
      Types: e=EMA, s=SMA, sm=SMMA, l=LWMA.
      Examples: ma_1="e,20" (EMA 20), ma_2="50" (SMA 50), ema_1="200".

    OSCILLATORS:
      rsi="14", stoch="5,3,3" (k,d,slowing), cci="14", wpr="14",
      mfi="14", momentum="14", demarker="14"

    TREND INDICATORS:
      macd="12,26,9" (fast,slow,signal), sar="0.02,0.2" (step,max),
      ichimoku="9,26,52" (tenkan,kijun,senkou)

    VOLATILITY:
      bb="20,0,2.0" (period,shift,deviation), atr="14",
      envelopes="14,0.1" (period,deviation), stddev="20"

    VOLUME: obv="0" (0=tick volume, 1=real volume)

    BILL WILLIAMS: alligator="13,8,5" (jaw,teeth,lips), fractals=True, ac=True, ao=True

    NOTE: Symbol names are CASE-SENSITIVE.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        symbol: MT5 trading symbol — case-sensitive (e.g. "BTCUSDz", "EURUSDm")
        timeframe: Candle timeframe — M1, M5, M15, M30, H1, H4, D1, W1, MN1
        count: Number of bars (1-5000). Mutually exclusive with rangeType.
        rangeType: Time period — e.g. "last-7-days", "last-hour", "today"
        volume: Include tick volume data in each bar
        dataField: Return single field as array — open, high, low, close, volume
        ma_1: Moving average 1 — "type,period" e.g. "e,20" (EMA 20) or "50" (SMA 50)
        ma_2: Moving average 2
        ma_3: Moving average 3
        ema_1: EMA — period e.g. "20"
        ema_2: EMA 2
        ema_3: EMA 3
        sma_1: SMA — period e.g. "50"
        sma_2: SMA 2
        lwma_1: LWMA — period
        smma_1: SMMA — period
        rsi: RSI period (e.g. "14")
        stoch: Stochastic — "k,d,slowing" (e.g. "5,3,3")
        cci: CCI period (e.g. "14")
        wpr: Williams %R period (e.g. "14")
        mfi: Money Flow Index period (e.g. "14")
        momentum: Momentum period (e.g. "14")
        demarker: DeMarker period (e.g. "14")
        macd: MACD — "fast,slow,signal" (e.g. "12,26,9")
        sar: Parabolic SAR — "step,maximum" (e.g. "0.02,0.2")
        ichimoku: Ichimoku — "tenkan,kijun,senkou" (e.g. "9,26,52")
        bb: Bollinger Bands — "period,shift,deviation" (e.g. "20,0,2.0")
        atr: ATR period (e.g. "14")
        envelopes: Envelopes — "period,deviation" (e.g. "14,0.1")
        stddev: Standard Deviation period (e.g. "20")
        obv: On Balance Volume — "0" for tick, "1" for real
        alligator: Alligator — "jaw,teeth,lips" (e.g. "13,8,5")
        fractals: Show Fractals (true/false)
        ac: Show Accelerator Oscillator (true/false)
        ao: Show Awesome Oscillator (true/false)
        pretend_date: Historical date simulation (YYYY-MM-DD)
        pretend_time: Historical time simulation (HH:MM)
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "symbol": symbol.strip(),
        "timeframe": timeframe.strip().upper() if timeframe else "",
    }
    if count and count > 0:
        params["count"] = count
    if rangeType:
        params["rangeType"] = rangeType
    if volume:
        params["volume"] = "true"
    if dataField:
        params["dataField"] = dataField

    # Moving averages
    indicator_map = {
        "ma_1": ma_1, "ma_2": ma_2, "ma_3": ma_3,
        "ema_1": ema_1, "ema_2": ema_2, "ema_3": ema_3,
        "sma_1": sma_1, "sma_2": sma_2,
        "lwma_1": lwma_1, "smma_1": smma_1,
        # Oscillators
        "rsi": rsi, "stoch": stoch, "cci": cci, "wpr": wpr,
        "mfi": mfi, "momentum": momentum, "demarker": demarker,
        # Trend
        "macd": macd, "sar": sar, "ichimoku": ichimoku,
        # Volatility
        "bb": bb, "atr": atr, "envelopes": envelopes, "stddev": stddev,
        # Volume
        "obv": obv,
        # Bill Williams
        "alligator": alligator,
    }
    for k, v in indicator_map.items():
        if v:
            params[k] = v
    if fractals:
        params["fractals"] = "true"
    if ac:
        params["ac"] = "true"
    if ao:
        params["ao"] = "true"

    if pretend_date:
        params["pretend_date"] = pretend_date
    if pretend_time:
        params["pretend_time"] = pretend_time

    result = _get("/api/mt5/market-data-api", params=params)
    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# CHART IMAGE
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_get_chart_image(
    api_key: str = "",
    symbol: str = "",
    timeframe: str = "",
    count: int = 0,
    rangeType: str = "",
    ma: str = "",
    quarters_s_n_r: bool = False,
    volume: bool = False,
    order_blocks: bool = False,
    width: int = 1200,
    height: int = 700,
    theme: str = "dark",
    entry: str = "",
    direction: str = "",
    sl: str = "",
    tp: str = "",
    sl_points: str = "",
    tp_points: str = "",
    pretend_date: str = "",
    pretend_time: str = "",
) -> list:
    """
    Generate a Japanese candlestick chart as a PNG image from MT5 data.
    Data comes directly from your MetaTrader 5 terminal via the EA bridge.

    Position drawing: set entry ("market" or "YYYY-MM-DD-HH:MM"), direction ("LONG"/"SHORT"),
    and sl/tp (absolute price) or sl_points/tp_points (distance in points).

    NOTE: Symbol names are CASE-SENSITIVE — use exact MT5 symbol names.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        symbol: MT5 trading symbol — case-sensitive (e.g. "BTCUSDz", "EURUSDm")
        timeframe: Candle timeframe — M1, M5, M15, M30, H1, H4, D1, W1, MN1
        count: Number of bars (1-5000, default 100). Mutually exclusive with rangeType.
        rangeType: Time period — e.g. "last-7-days", "last-hour", "today"
        ma: Comma-separated MA periods (e.g. "20,50,200")
        quarters_s_n_r: Show quarter-based S&R levels
        volume: Show volume panel
        order_blocks: Show order blocks (requires quarters_s_n_r)
        width: Image width in pixels (400-3840, default 1200)
        height: Image height in pixels (300-2160, default 700)
        theme: "dark" or "light" (default "dark")
        entry: Position entry — "market" or datetime "YYYY-MM-DD-HH:MM"
        direction: Position direction — "LONG" or "SHORT"
        sl: Stop loss absolute price
        tp: Take profit absolute price
        sl_points: Stop loss distance in points (alternative to sl)
        tp_points: Take profit distance in points (alternative to tp)
        pretend_date: Historical date simulation (YYYY-MM-DD)
        pretend_time: Historical time simulation (HH:MM)
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "symbol": symbol.strip(),  # NOT uppercased — MT5 symbols are case-sensitive
        "timeframe": timeframe.strip().upper() if timeframe else "",
        "width": width,
        "height": height,
        "theme": theme,
    }
    if count and count > 0:
        params["count"] = count
    if rangeType:
        params["rangeType"] = rangeType
    if ma:
        params["ma"] = ma
    if quarters_s_n_r:
        params["quarters_s_n_r"] = "true"
    if volume:
        params["volume"] = "true"
    if order_blocks:
        params["order_blocks"] = "true"
    if entry:
        params["entry"] = entry
    if direction:
        params["direction"] = direction
    if sl:
        params["sl"] = sl
    if tp:
        params["tp"] = tp
    if sl_points:
        params["sl_points"] = sl_points
    if tp_points:
        params["tp_points"] = tp_points
    if pretend_date:
        params["pretend_date"] = pretend_date
    if pretend_time:
        params["pretend_time"] = pretend_time

    result = _get("/api/mt5/chart-image", params=params)

    if isinstance(result, dict) and result.get("_image"):
        from mcp.types import ImageContent, TextContent
        img_data = base64.b64encode(result["_data"]).decode("utf-8")
        return [
            ImageContent(type="image", data=img_data, mimeType="image/png"),
            TextContent(type="text", text=f"MT5 Chart: {symbol} {timeframe}"),
        ]

    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# TRADING — Open Positions & Pending Orders
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_trade(
    api_key: str = "",
    action: str = "",
    symbol: str = "",
    volume: str = "",
    sl: str = "",
    tp: str = "",
    price: str = "",
    ticket: str = "",
    new_value: str = "",
) -> str:
    """
    Execute trading actions on MetaTrader 5 via the EA bridge.
    Use this tool for OPENING new positions and placing pending orders.

    OPEN POSITIONS:
      action=BUY — Market buy. Requires: symbol, volume. Optional: sl, tp
      action=SELL — Market sell. Requires: symbol, volume. Optional: sl, tp

    PENDING ORDERS:
      action=BUY_LIMIT — Buy at lower price. Requires: symbol, volume, price. Optional: sl, tp
      action=SELL_LIMIT — Sell at higher price. Requires: symbol, volume, price. Optional: sl, tp
      action=BUY_STOP — Buy at higher price. Requires: symbol, volume, price. Optional: sl, tp
      action=SELL_STOP — Sell at lower price. Requires: symbol, volume, price. Optional: sl, tp

    NOTE: Symbol names are CASE-SENSITIVE — use exact MT5 symbol names.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        action: Trading action (BUY, SELL, BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP)
        symbol: MT5 trading symbol — case-sensitive (e.g. "BTCUSDz")
        volume: Trade volume in lots (e.g. "0.01") — required for opening trades
        sl: Stop loss price (absolute) — optional for open trades
        tp: Take profit price (absolute) — optional for open trades
        price: Limit/stop order price — required for pending orders
        ticket: Position or order ID — for advanced use
        new_value: New value for advanced use
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "action": action.strip().upper(),
    }
    if symbol:
        params["symbol"] = symbol.strip()  # NOT uppercased
    if volume:
        params["volume"] = volume
    if sl:
        params["sl"] = sl
    if tp:
        params["tp"] = tp
    if price:
        params["price"] = price
    if ticket:
        params["ticket"] = ticket
    if new_value:
        params["new_value"] = new_value

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_close_positions(
    api_key: str = "",
    action: str = "",
    symbol: str = "",
    ticket: str = "",
) -> str:
    """
    Close positions on MetaTrader 5 — by ticket, by symbol, or all at once.

    CLOSE ACTIONS:
      action=CLOSE — Close a single position. Requires: ticket OR symbol
      action=CLOSE_ALL — Close ALL open positions. Optional: symbol (to filter by symbol)
      action=CLOSE_LOSS — Close only LOSING positions. Optional: symbol (to filter)
      action=CLOSE_PROFIT — Close only PROFITABLE positions. Optional: symbol (to filter)

    NOTE: Symbol names are CASE-SENSITIVE.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        action: Close action — CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT
        symbol: MT5 symbol to filter by (case-sensitive). Use "ALL" or omit for all symbols.
        ticket: Position ticket ID — required for CLOSE (single position)
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "action": action.strip().upper(),
    }
    if symbol:
        params["symbol"] = symbol.strip()
    if ticket:
        params["ticket"] = ticket

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_modify_position(
    api_key: str = "",
    action: str = "",
    ticket: str = "",
    new_value: str = "",
    symbol: str = "",
) -> str:
    """
    Modify positions or pending orders on MetaTrader 5 — change SL, TP,
    break even, trailing stop, or modify/delete pending orders.

    MODIFY POSITIONS:
      action=MODIFY_TP — Set/change take profit. Requires: ticket, new_value (price)
      action=MODIFY_SL — Set/change stop loss. Requires: ticket, new_value (price)
      action=BREAK_EVEN — Move SL to entry price. Requires: ticket
      action=BREAK_EVEN_ALL — Break even ALL positions. Optional: symbol
      action=TRAIL_SL — Set trailing stop in points. Requires: ticket, new_value (points distance)

    MANAGE PENDING ORDERS:
      action=DELETE_ORDER — Cancel a pending order. Requires: ticket
      action=DELETE_ALL_ORDERS — Cancel ALL pending orders. Optional: symbol
      action=MODIFY_ORDER — Change pending order price. Requires: ticket, new_value (new price)

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        action: Modify action — MODIFY_TP, MODIFY_SL, BREAK_EVEN, BREAK_EVEN_ALL, TRAIL_SL, DELETE_ORDER, DELETE_ALL_ORDERS, MODIFY_ORDER
        ticket: Position or order ticket ID — required for most actions
        new_value: New price for TP/SL/ORDER modifications, or points distance for TRAIL_SL
        symbol: MT5 symbol to filter (for BREAK_EVEN_ALL, DELETE_ALL_ORDERS)
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "action": action.strip().upper(),
    }
    if ticket:
        params["ticket"] = ticket
    if new_value:
        params["new_value"] = new_value
    if symbol:
        params["symbol"] = symbol.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# ORDERS & POSITIONS — Filtered Views
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_get_positions(
    api_key: str = "",
    filter_symbol: str = "",
) -> str:
    """
    Get all currently OPEN (running) positions from MetaTrader 5.
    Returns position details including symbol, volume, entry price, SL, TP, profit.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        filter_symbol: Filter by symbol (case-sensitive, e.g. "BTCUSDz"). Omit for all symbols.
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "filter_running": "true",
    }
    if filter_symbol:
        params["filter_symbol"] = filter_symbol.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_get_pending_orders(
    api_key: str = "",
    filter_symbol: str = "",
) -> str:
    """
    Get all PENDING orders from MetaTrader 5 (buy limit, sell limit,
    buy stop, sell stop). These are orders waiting to be triggered.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        filter_symbol: Filter by symbol (case-sensitive). Omit for all symbols.
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "filter_pending": "true",
    }
    if filter_symbol:
        params["filter_symbol"] = filter_symbol.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_get_profitable_orders(
    api_key: str = "",
    filter_symbol: str = "",
) -> str:
    """
    Get only PROFITABLE open positions from MetaTrader 5.
    Useful for reviewing winners, setting break-even, or taking partial profits.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        filter_symbol: Filter by symbol (case-sensitive). Omit for all symbols.
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "filter_profit": "true",
    }
    if filter_symbol:
        params["filter_symbol"] = filter_symbol.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_get_losing_orders(
    api_key: str = "",
    filter_symbol: str = "",
) -> str:
    """
    Get only LOSING open positions from MetaTrader 5.
    Useful for risk review, deciding what to close, or cutting losses.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        filter_symbol: Filter by symbol (case-sensitive). Omit for all symbols.
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "filter_loss": "true",
    }
    if filter_symbol:
        params["filter_symbol"] = filter_symbol.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_get_orders(
    api_key: str = "",
    filter_running: bool = False,
    filter_pending: bool = False,
    filter_closed: bool = False,
    filter_profit: bool = False,
    filter_loss: bool = False,
    filter_symbol: str = "",
    filter_comment: str = "",
) -> str:
    """
    Get orders from MetaTrader 5 with flexible filters. By default returns ALL orders.
    Use the specific tools (mt5_get_positions, mt5_get_pending_orders, etc.) for
    common queries, or use this tool for custom combined filters.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        filter_running: Show only running (open) positions
        filter_pending: Show only pending orders
        filter_closed: Show only closed/filled orders
        filter_profit: Show only profitable positions
        filter_loss: Show only losing positions
        filter_symbol: Filter by symbol (case-sensitive, e.g. "BTCUSDz")
        filter_comment: Filter by order comment text
    """
    params: dict[str, Any] = {"api_key": _key(api_key)}
    if filter_running:
        params["filter_running"] = "true"
    if filter_pending:
        params["filter_pending"] = "true"
    if filter_closed:
        params["filter_closed"] = "true"
    if filter_profit:
        params["filter_profit"] = "true"
    if filter_loss:
        params["filter_loss"] = "true"
    if filter_symbol:
        params["filter_symbol"] = filter_symbol.strip()
    if filter_comment:
        params["filter_comment"] = filter_comment.strip()

    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# TRADING — History & Profit
# ═══════════════════════════════════════════════════════════════════════════════


@mcp.tool()
def mt5_get_trade_history(
    api_key: str = "",
    history: str = "",
) -> str:
    """
    Get trade history from MetaTrader 5 — recently filled/closed trades
    with timestamps, entry/exit prices, profit, and trade details.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        history: Time filter — "today", "last-hour", "last-10", "last-20", "last-7days", "last-30days"
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "history": history,
    }
    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


@mcp.tool()
def mt5_get_profit_summary(
    api_key: str = "",
    profit: str = "",
) -> str:
    """
    Get profit/loss summary from MetaTrader 5 for a time period.
    Returns total P&L, number of trades, win rate, and breakdown.

    Args:
        api_key: Your Arrissa API key (auto-configured if omitted)
        profit: Period — "today", "last-hour", "this-week", "this-month", "last-7days", "last-30days"
    """
    params: dict[str, Any] = {
        "api_key": _key(api_key),
        "profit": profit,
    }
    result = _get("/api/mt5/order-api", params=params)
    return _fmt(result)


# ═══════════════════════════════════════════════════════════════════════════════
# RUN
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Arrissa MT5 MCP Server")
    parser.add_argument("--sse", action="store_true", help="Run with SSE transport (for remote connections)")
    parser.add_argument("--host", default=os.environ.get("MT5_MCP_HOST", "0.0.0.0"), help="SSE bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MT5_MCP_PORT", "5003")), help="SSE bind port (default: 5003)")
    parser.add_argument("--mount-path", default=os.environ.get("MT5_MCP_MOUNT_PATH", "/"), help="Mount path prefix (default: /)")
    args = parser.parse_args()

    transport = "sse" if args.sse or os.environ.get("MT5_MCP_TRANSPORT", "").lower() == "sse" else "stdio"

    if transport == "sse":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        if args.mount_path != "/":
            mcp.settings.mount_path = args.mount_path
        print(f"Starting Arrissa MT5 MCP Server (SSE) on {args.host}:{args.port}")
        print(f"  API: {API_BASE}")
        print(f"  Mount path: {args.mount_path}")
        print(f"  SSE endpoint: http://{args.host}:{args.port}{args.mount_path.rstrip('/')}/sse")
        mcp.run(transport="sse")
    else:
        mcp.run(transport="stdio")
