"""
MT5 TMP Tool Seeder — Indexes all MT5 API tools into the TMP registry.

This script seeds MT5-specific tool definitions into the shared asp_tools
table with precomputed embeddings. The MT5 TMP routes filter by mt5_*
category to keep them separate from TradeLocker tools.

Run:  python mt5_tmp_seed_tools.py
"""

import sys
import os

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database import engine, Base, SessionLocal
from app.models.tmp_tool import TMPTool
from app.tmp_embeddings import compute_embeddings_batch, build_tool_embedding_text
from app.mt5_tmp_embeddings import rebuild_mt5_faiss_index
from sqlalchemy import text


# ═══════════════════════════════════════════════════════════════════════════════
# MT5 TOOL DEFINITIONS
# ═══════════════════════════════════════════════════════════════════════════════

MT5_TOOLS = [
    {
        "name": "mt5_get_market_data",
        "description": "Get OHLCV candlestick bars and current price for any MetaTrader 5 symbol. Use when someone wants to SEE a price, CHECK a price, know WHAT something is trading at, or get market data. Symbol names are CASE-SENSITIVE (e.g. BTCUSDz, EURUSDm, XAUUSDz). Supports 20+ range types and dataField filtering.",
        "category": "mt5_market_data",
        "tags": ["price", "quote", "market data", "candles", "OHLCV", "current price", "what is trading at", "how much is", "look up price"],
        "examples": [
            "what is the price of EURUSD",
            "how much is gold right now",
            "check the current price of bitcoin",
            "show me EURUSD market data",
            "what is XAUUSD trading at",
            "pull up the price",
            "see the price of gold",
            "get MT5 candle data",
            "last 7 days of EURUSD",
            "what's the closing price",
        ],
        "endpoint": "/api/mt5/market-data-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz, EURUSDm)"},
            "timeframe": {"type": "str", "required": False, "description": "Candle timeframe: M1, M5, M15, M30, H1, H4, D1, W1, MN1"},
            "count": {"type": "int", "required": False, "description": "Number of bars (1-5000). Mutually exclusive with rangeType"},
            "rangeType": {"type": "str", "required": False, "description": "Time period e.g. last-7-days, last-hour, today. Mutually exclusive with count"},
            "volume": {"type": "bool", "required": False, "description": "Include tick volume data (true/false/1/0)"},
            "candle-volume": {"type": "bool", "required": False, "description": "Alternative param for volume (true/false/1/0)"},
            "candlevolume": {"type": "bool", "required": False, "description": "Alternative param for volume (true/false/1/0)"},
            "dataField": {"type": "str", "required": False, "description": "Return single field as array: open, high, low, close, volume"},
            "pretend_date": {"type": "str", "required": False, "description": "Simulate different date (YYYY-MM-DD)"},
            "pretend_time": {"type": "str", "required": False, "description": "Simulate different time (HH:MM)"},
        },
        "parameter_values": {
            "timeframe": ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"],
            "count": "1–5000",
            "rangeType": [
                "last-X-minutes (X=1–1440)", "last-hour", "last-6-hours", "last-12-hours", "last-48-hours",
                "last-3-days", "last-4-days", "last-5-days", "last-7-days", "last-14-days", "last-30-days",
                "today", "yesterday", "this-week", "last-week", "this-month", "last-month", "last-3-months",
                "last-6-months", "this-year", "last-12-months", "future"
            ],
            "dataField": ["open", "high", "low", "close", "volume"],
            "volume": ["true", "false", "1", "0"],
            "candle-volume": ["true", "false", "1", "0"],
            "candlevolume": ["true", "false", "1", "0"],
            "pretend_date": "YYYY-MM-DD (valid date)",
            "pretend_time": "HH:MM (24h, valid time)"
        },
    },
    {
        "name": "mt5_get_market_data_with_indicators",
        "description": "Get OHLCV candlestick bars from MT5 WITH technical indicators. Supports 30+ indicators: RSI, MACD, Bollinger Bands, ATR, Stochastic, Ichimoku, CCI, SAR, MFI, OBV, Alligator, Fractals, EMA, SMA, SMMA, LWMA. Use when the user wants technical analysis data or indicator values.",
        "category": "mt5_market_data",
        "tags": ["RSI", "MACD", "bollinger", "ATR", "stochastic", "ichimoku", "EMA", "SMA", "indicators", "technical analysis", "overbought", "oversold"],
        "examples": [
            "what's the RSI on EURUSD",
            "show me MACD for gold",
            "is EURUSD overbought",
            "bollinger bands for XAUUSD",
            "EMA 20 and 50 on EURUSD",
            "technical analysis on bitcoin",
            "stochastic oscillator for gold",
            "ichimoku cloud on EURUSD",
            "what do the indicators say",
            "show ATR for XAUUSD",
        ],
        "endpoint": "/api/mt5/market-data-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive"},
            "timeframe": {"type": "str", "required": False, "description": "M1, M5, M15, M30, H1, H4, D1, W1, MN1"},
            "count": {"type": "int", "required": False, "description": "Number of bars (1-5000)"},
            "rangeType": {"type": "str", "required": False, "description": "Time period e.g. last-7-days, today"},
            "rsi": {"type": "str", "required": False, "description": "RSI period e.g. 14"},
            "macd": {"type": "str", "required": False, "description": "MACD fast,slow,signal e.g. 12,26,9"},
            "bb": {"type": "str", "required": False, "description": "Bollinger Bands period,shift,deviation e.g. 20,0,2.0"},
            "atr": {"type": "str", "required": False, "description": "ATR period e.g. 14"},
            "stoch": {"type": "str", "required": False, "description": "Stochastic k,d,slowing e.g. 5,3,3"},
            "ichimoku": {"type": "str", "required": False, "description": "Ichimoku tenkan,kijun,senkou e.g. 9,26,52"},
            "sar": {"type": "str", "required": False, "description": "Parabolic SAR step,max e.g. 0.02,0.2"},
            "cci": {"type": "str", "required": False, "description": "CCI period e.g. 14"},
            "ma_1": {"type": "str", "required": False, "description": "Moving average — type,period e.g. e,20 (EMA 20)"},
            "ema_1": {"type": "str", "required": False, "description": "EMA period e.g. 200"},
            "sma_1": {"type": "str", "required": False, "description": "SMA period e.g. 50"},
        },
        "parameter_values": {
            "timeframe": ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"],
            "count": "1–5000",
            "rangeType": ["last-X-minutes", "last-hour", "last-7-days", "today", "yesterday", "this-week", "last-week", "this-month", "last-month"],
            "rsi": "Period integer, e.g. 14",
            "macd": "fast,slow,signal e.g. 12,26,9",
            "bb": "period,shift,deviation e.g. 20,0,2.0",
            "atr": "Period integer, e.g. 14",
            "stoch": "k,d,slowing e.g. 5,3,3",
            "ichimoku": "tenkan,kijun,senkou e.g. 9,26,52",
            "sar": "step,max e.g. 0.02,0.2",
            "cci": "Period integer, e.g. 14",
            "ma_1": "type,period — types: e=EMA, s=SMA, m=SMMA, l=LWMA. e.g. e,20",
            "ema_1": "Period integer (use ema_1, ema_2, ema_3 for multiple), e.g. 200",
            "sma_1": "Period integer (use sma_1, sma_2, sma_3 for multiple), e.g. 50",
        },
    },
    {
        "name": "mt5_get_chart_image",
        "description": "Generate a Japanese candlestick chart as a PNG image from MetaTrader 5 data. Supports moving averages, support/resistance levels, volume, order blocks, and position drawing with entry/SL/TP visualization. Symbol names are CASE-SENSITIVE.",
        "category": "mt5_chart",
        "tags": ["chart", "image", "picture", "visual", "draw", "plot", "candlestick chart", "screenshot", "graph"],
        "examples": [
            "show me a chart of EURUSD",
            "draw a chart for gold",
            "I want to see a picture of the market",
            "generate a candlestick chart",
            "plot EURUSD for me",
            "visualize the price action",
            "chart image for XAUUSD",
            "draw my trade on a chart",
            "let me see what gold looks like",
            "screenshot of the chart",
        ],
        "endpoint": "/api/mt5/chart-image",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz, EURUSDm)"},
            "timeframe": {"type": "str", "required": True, "description": "Candle timeframe: M1, M5, M15, M30, H1, H4, D1, W1, MN1"},
            "count": {"type": "int", "required": False, "description": "Number of bars (default 100)"},
            "rangeType": {"type": "str", "required": False, "description": "Time period e.g. last-7-days, today"},
            "width": {"type": "int", "required": False, "description": "Image width in pixels (400-3840, default 1200)"},
            "height": {"type": "int", "required": False, "description": "Image height in pixels (300-2160, default 700)"},
            "theme": {"type": "str", "required": False, "description": "dark or light (default dark)"},
            "ma": {"type": "str", "required": False, "description": "Comma-separated MA periods (e.g. 20,50,200)"},
            "entry": {"type": "str", "required": False, "description": "Position entry: 'market' or datetime YYYY-MM-DD-HH:MM"},
            "direction": {"type": "str", "required": False, "description": "Position direction: LONG or SHORT"},
            "sl": {"type": "str", "required": False, "description": "Stop loss absolute price"},
            "tp": {"type": "str", "required": False, "description": "Take profit absolute price"},
        },
        "parameter_values": {
            "timeframe": ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"],
            "count": "1–5000 (default 100)",
            "rangeType": ["last-7-days", "last-30-days", "today", "this-week", "this-month"],
            "width": "400–3840 (default 1200)",
            "height": "300–2160 (default 700)",
            "theme": ["dark", "light"],
            "ma": "Comma-separated periods, e.g. 20,50,200",
            "entry": ["market", "YYYY-MM-DD-HH:MM datetime"],
            "direction": ["LONG", "SHORT"],
            "sl": "Absolute price",
            "tp": "Absolute price",
        },
    },
    {
        "name": "mt5_trade",
        "description": "Execute trading actions on MetaTrader 5 — BUY or SELL at market, or place pending orders (BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP). Use ONLY when the user explicitly wants to OPEN a new trade or place a new order.",
        "category": "mt5_trading",
        "tags": ["buy", "sell", "open trade", "place order", "execute", "enter position", "go long", "go short", "limit order", "stop order", "new trade", "enter trade", "make a trade"],
        "examples": [
            "buy EURUSD",
            "sell gold",
            "open a buy on bitcoin",
            "go long on EURUSD",
            "go short on XAUUSD",
            "buy 0.1 lots of EURUSD",
            "place a buy limit order",
            "place a sell stop order",
            "enter a position on gold",
            "execute a buy trade",
            "enter a new trade",
            "I want to make a trade",
            "new trade on gold",
            "open a position",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "action": {"type": "str", "required": True, "description": "BUY, SELL, BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz)"},
            "volume": {"type": "str", "required": True, "description": "Trade volume in lots (e.g. 0.01)"},
            "sl": {"type": "str", "required": False, "description": "Stop loss absolute price"},
            "tp": {"type": "str", "required": False, "description": "Take profit absolute price"},
            "price": {"type": "str", "required": False, "description": "Limit/stop order price"},
        },
        "parameter_values": {
            "action": ["BUY", "SELL", "BUY_LIMIT", "SELL_LIMIT", "BUY_STOP", "SELL_STOP"],
            "symbol": "Case-sensitive MT5 symbol (e.g. BTCUSDz, EURUSDm, XAUUSDz)",
            "volume": "Lots as decimal, e.g. 0.01, 0.1, 1.0",
            "sl": "Absolute stop loss price",
            "tp": "Absolute take profit price",
            "price": "Required for LIMIT and STOP orders — the trigger price",
        },
    },
    {
        "name": "mt5_close_positions",
        "description": "Close positions on MetaTrader 5 — close a single position by ticket, close all positions, close only losing positions, or close only profitable positions.",
        "category": "mt5_trading",
        "tags": ["close", "exit", "shut down", "get out", "close all", "close losses", "close winners"],
        "examples": [
            "close all my trades",
            "close everything",
            "get me out of all positions",
            "close my losing trades",
            "cut my losses",
            "close the winners",
            "close my EURUSD position",
            "exit all trades",
            "shut down all positions",
            "I want out of my trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "action": {"type": "str", "required": True, "description": "CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT"},
            "symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive). ALL or omit for all."},
            "ticket": {"type": "str", "required": False, "description": "Position ticket ID for single close"},
        },
        "parameter_values": {
            "action": ["CLOSE", "CLOSE_ALL", "CLOSE_LOSS", "CLOSE_PROFIT"],
            "symbol": "Case-sensitive MT5 symbol or omit for all",
            "ticket": "Position ticket ID (integer) for single close",
        },
    },
    {
        "name": "mt5_modify_position",
        "description": "Modify positions and pending orders on MetaTrader 5 — change stop loss, take profit, move to break even, set trailing stop, or modify/delete pending orders.",
        "category": "mt5_trading",
        "tags": ["modify", "change", "adjust", "stop loss", "take profit", "break even", "trailing stop", "move SL", "move TP", "protect", "secure", "delete order"],
        "examples": [
            "set a stop loss",
            "change my take profit",
            "move stop loss to break even",
            "break even on all trades",
            "add a trailing stop",
            "move my SL to 1.0500",
            "change TP to 2000",
            "delete my pending order",
            "protect my trade",
            "secure my profits",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "action": {"type": "str", "required": True, "description": "MODIFY_TP, MODIFY_SL, BREAK_EVEN, BREAK_EVEN_ALL, TRAIL_SL, DELETE_ORDER, DELETE_ALL_ORDERS, MODIFY_ORDER"},
            "ticket": {"type": "str", "required": False, "description": "Position or order ticket ID"},
            "new_value": {"type": "str", "required": False, "description": "New price for TP/SL/ORDER or points for TRAIL_SL"},
            "symbol": {"type": "str", "required": False, "description": "Filter for bulk actions (BREAK_EVEN_ALL, DELETE_ALL_ORDERS)"},
        },
        "parameter_values": {
            "action": ["MODIFY_TP", "MODIFY_SL", "BREAK_EVEN", "BREAK_EVEN_ALL", "TRAIL_SL", "DELETE_ORDER", "DELETE_ALL_ORDERS", "MODIFY_ORDER"],
            "ticket": "Position or order ticket ID (integer)",
            "new_value": "New absolute price for TP/SL/ORDER, or distance in points for TRAIL_SL",
            "symbol": "Case-sensitive MT5 symbol — for BREAK_EVEN_ALL, DELETE_ALL_ORDERS",
        },
    },
    {
        "name": "mt5_get_positions",
        "description": "Get currently OPEN positions from MetaTrader 5. Shows what trades are running right now — symbol, direction, volume, entry price, current price, profit, SL, TP.",
        "category": "mt5_positions",
        "tags": ["open positions", "running trades", "active trades", "what am I holding", "current trades", "what's open", "exposure"],
        "examples": [
            "what trades do I have open",
            "show my open positions",
            "what's running right now",
            "do I have any trades open",
            "what am I holding",
            "my current trades",
            "any active trades",
            "what is my exposure",
            "show running positions",
            "list my open trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_running": {"type": "str", "required": True, "description": "Always 'true' — returns running positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
        "parameter_values": {
            "filter_running": ["true"],
            "filter_symbol": "Case-sensitive MT5 symbol",
        },
    },
    {
        "name": "mt5_get_pending_orders",
        "description": "Get all PENDING orders from MetaTrader 5 — buy limits, sell limits, buy stops, sell stops. Orders waiting to be triggered at a specific price.",
        "category": "mt5_orders",
        "tags": ["pending orders", "limit orders", "stop orders", "waiting", "queued", "unfilled", "not triggered"],
        "examples": [
            "do I have any pending orders",
            "show my pending orders",
            "any limit orders waiting",
            "what orders haven't triggered yet",
            "orders waiting to fill",
            "check my pending trades",
            "any buy limits or sell stops",
            "unfilled orders",
            "queued orders",
            "what's pending",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_pending": {"type": "str", "required": True, "description": "Always 'true' — returns pending orders"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
        "parameter_values": {
            "filter_pending": ["true"],
            "filter_symbol": "Case-sensitive MT5 symbol",
        },
    },
    {
        "name": "mt5_get_profitable_orders",
        "description": "Get only PROFITABLE open positions from MetaTrader 5. Shows positions currently in the green — useful for reviewing winners or setting break-even.",
        "category": "mt5_positions",
        "tags": ["profitable", "winners", "green", "winning trades", "positive", "in profit"],
        "examples": [
            "which trades are winning",
            "show my profitable positions",
            "what's in the green",
            "which trades are making money",
            "show me my winners",
            "what positions are in profit",
            "my green trades",
            "any winning positions",
            "which trades are up",
            "show positive trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_profit": {"type": "str", "required": True, "description": "Always 'true' — returns profitable positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
        "parameter_values": {
            "filter_profit": ["true"],
            "filter_symbol": "Case-sensitive MT5 symbol",
        },
    },
    {
        "name": "mt5_get_losing_orders",
        "description": "Get only LOSING open positions from MetaTrader 5. Shows positions currently in the red — useful for risk review or deciding what to cut.",
        "category": "mt5_positions",
        "tags": ["losing", "losers", "red", "underwater", "negative", "in loss", "bleeding"],
        "examples": [
            "which trades are losing",
            "show me what's in the red",
            "what positions are losing money",
            "am I losing on anything",
            "show my losing trades",
            "what's underwater",
            "which trades are down",
            "any trades in the red",
            "show negative positions",
            "which trades should I worry about",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_loss": {"type": "str", "required": True, "description": "Always 'true' — returns losing positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
        "parameter_values": {
            "filter_loss": ["true"],
            "filter_symbol": "Case-sensitive MT5 symbol",
        },
    },
    {
        "name": "mt5_get_orders",
        "description": "Get orders from MetaTrader 5 with flexible combined filters. Supports running, pending, closed, profit, loss, symbol, comment filters together. Use for custom multi-filter queries or full order reports.",
        "category": "mt5_orders",
        "tags": ["all orders", "combined filter", "full order report", "custom query", "multi-filter", "closed orders"],
        "examples": [
            "show me all my orders",
            "list everything on MT5",
            "show closed orders",
            "filter orders by symbol",
            "full order report",
            "show orders with this comment",
            "give me a complete view",
            "orders filtered by EURUSD",
            "show all types of orders",
            "combined order query",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_running": {"type": "bool", "required": False, "description": "Show only running (open) orders"},
            "filter_pending": {"type": "bool", "required": False, "description": "Show only pending orders"},
            "filter_closed": {"type": "bool", "required": False, "description": "Show only closed orders"},
            "filter_profit": {"type": "bool", "required": False, "description": "Show only profitable orders"},
            "filter_loss": {"type": "bool", "required": False, "description": "Show only losing orders"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
            "filter_comment": {"type": "str", "required": False, "description": "Filter by order comment"},
        },
        "parameter_values": {
            "filter_running": ["true", "false"],
            "filter_pending": ["true", "false"],
            "filter_closed": ["true", "false"],
            "filter_profit": ["true", "false"],
            "filter_loss": ["true", "false"],
            "filter_symbol": "Case-sensitive MT5 symbol",
            "filter_comment": "Order comment string",
        },
    },
    {
        "name": "mt5_get_trade_history",
        "description": "Get trade history from MetaTrader 5 — closed/filled trades from the past. Use when someone asks what they traded recently, their activity log, or past trade details.",
        "category": "mt5_history",
        "tags": ["history", "past trades", "closed trades", "recent trades", "what did I trade", "filled", "activity log", "trade log"],
        "examples": [
            "show my trade history",
            "what did I trade today",
            "my recent trades",
            "show me my last 10 trades",
            "what trades have I closed",
            "trading history this week",
            "what happened with my trades",
            "how many trades did I take today",
            "show me what I've been trading",
            "past trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "history": {"type": "str", "required": True, "description": "Time filter: today, last-hour, last-10, last-20, last-7days, last-30days"},
        },
        "parameter_values": {
            "history": ["today", "last-hour", "last-10", "last-20", "last-7days", "last-30days"],
        },
    },
    {
        "name": "mt5_get_profit_summary",
        "description": "Get profit/loss summary and account performance from MetaTrader 5. Shows how much money you made or lost, your balance status, and overall P&L. This is the closest tool to checking your account balance on MT5.",
        "category": "mt5_account",
        "tags": ["profit", "loss", "P&L", "performance", "balance", "how much made", "how much lost", "am I profitable", "my money", "account performance", "results", "how am I doing"],
        "examples": [
            "what is my balance",
            "how much money do I have",
            "how much money did I make today",
            "am I profitable",
            "what's my P&L",
            "how am I doing this week",
            "my balance",
            "did I make or lose money",
            "show my trading performance",
            "what's my total profit",
            "how much have I lost",
            "my balance and profit",
            "account performance report",
            "am I making money or losing",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "profit": {"type": "str", "required": True, "description": "Period: today, last-hour, this-week, this-month, last-7days, last-30days"},
        },
        "parameter_values": {
            "profit": ["today", "last-hour", "this-week", "this-month", "last-7days", "last-30days"],
        },
    },
]


# ═══════════════════════════════════════════════════════════════════════════════
# SEED
# ═══════════════════════════════════════════════════════════════════════════════

def seed_mt5_tools():
    """Seed all MT5 tools into the TMP registry with embeddings."""
    # Ensure table exists
    Base.metadata.create_all(bind=engine)

    # Ensure parameter_values column exists (migration for existing installs)
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE asp_tools ADD COLUMN parameter_values JSON"))
            conn.commit()
            print("Added parameter_values column to asp_tools table.")
        except Exception:
            pass  # Column already exists

    print(f"Seeding {len(MT5_TOOLS)} MT5 tools into TMP registry...")

    # Build embedding texts
    texts = []
    for tool in MT5_TOOLS:
        text = build_tool_embedding_text(
            name=tool["name"],
            description=tool["description"],
            parameters=tool.get("parameters"),
            examples=tool.get("examples"),
            tags=tool.get("tags"),
            category=tool.get("category"),
        )
        texts.append(text)

    # Batch compute embeddings
    print("Computing embeddings (this may take a moment on first run)...")
    embeddings = compute_embeddings_batch(texts)
    print(f"Computed {len(embeddings)} embeddings (dimension: {len(embeddings[0]) if embeddings else 0})")

    # Save to database
    db = SessionLocal()
    try:
        for i, tool in enumerate(MT5_TOOLS):
            existing = db.query(TMPTool).filter(TMPTool.name == tool["name"]).first()

            if existing:
                existing.description = tool["description"]
                existing.parameters = tool.get("parameters")
                existing.category = tool.get("category")
                existing.tags = tool.get("tags")
                existing.examples = tool.get("examples")
                existing.endpoint = tool.get("endpoint")
                existing.method = tool.get("method", "GET")
                existing.parameter_values = tool.get("parameter_values")
                existing.embedding = embeddings[i] if i < len(embeddings) else None
                existing.embedding_text = texts[i]
                print(f"  Updated: {tool['name']}")
            else:
                new_tool = TMPTool(
                    name=tool["name"],
                    description=tool["description"],
                    parameters=tool.get("parameters"),
                    category=tool.get("category"),
                    tags=tool.get("tags"),
                    examples=tool.get("examples"),
                    endpoint=tool.get("endpoint"),
                    method=tool.get("method", "GET"),
                    parameter_values=tool.get("parameter_values"),
                    embedding=embeddings[i] if i < len(embeddings) else None,
                    embedding_text=texts[i],
                )
                db.add(new_tool)
                print(f"  Added: {tool['name']}")

        db.commit()
        print(f"\nDone! {len(MT5_TOOLS)} MT5 tools seeded into TMP registry.")

        # Build MT5 FAISS index from seeded tools
        print("Building MT5 FAISS vector index...")
        idx = rebuild_mt5_faiss_index()
        print(f"MT5 FAISS index built: {idx.tool_count} tools → {idx.total_vectors} vectors")
        print("MT5 TMP is ready to serve tool discovery requests at /mt5-tmp/search")

    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_mt5_tools()
