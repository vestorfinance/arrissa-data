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


# ═══════════════════════════════════════════════════════════════════════════════
# MT5 TOOL DEFINITIONS
# ═══════════════════════════════════════════════════════════════════════════════

MT5_TOOLS = [
    {
        "name": "mt5_get_market_data",
        "description": "Get OHLCV candlestick bars for any MetaTrader 5 symbol. Data comes directly from your MT5 terminal via the EA bridge. Symbol names are CASE-SENSITIVE — use exactly the symbol name from your broker (e.g. BTCUSDz, EURUSDm, XAUUSDz). Supports 20+ range types and dataField filtering.",
        "category": "mt5_market_data",
        "tags": ["mt5", "metatrader", "market data", "candles", "OHLCV", "price", "bars"],
        "examples": [
            "get MT5 price data for BTCUSDz",
            "show MT5 candles for EURUSD",
            "MT5 market data",
            "get metatrader data",
            "MT5 last 7 days XAUUSD",
            "metatrader 5 candles",
            "get only closing prices from MT5",
        ],
        "endpoint": "/api/mt5/market-data-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz, EURUSDm)"},
            "timeframe": {"type": "str", "required": False, "description": "Candle timeframe: M1, M5, M15, M30, H1, H4, D1, W1, MN1"},
            "count": {"type": "int", "required": False, "description": "Number of bars (1-5000). Mutually exclusive with rangeType"},
            "rangeType": {"type": "str", "required": False, "description": "Time period e.g. last-7-days, last-hour, today. Mutually exclusive with count"},
            "volume": {"type": "bool", "required": False, "description": "Include tick volume data"},
            "dataField": {"type": "str", "required": False, "description": "Return single field as array: open, high, low, close, volume"},
            "pretend_date": {"type": "str", "required": False, "description": "Simulate different date (YYYY-MM-DD)"},
            "pretend_time": {"type": "str", "required": False, "description": "Simulate different time (HH:MM)"},
        },
    },
    {
        "name": "mt5_get_market_data_with_indicators",
        "description": "Get OHLCV candlestick bars from MT5 WITH technical indicators calculated by the EA. Supports 30+ indicators: RSI, MACD, Bollinger Bands, ATR, Stochastic, Ichimoku, CCI, SAR, MFI, OBV, Alligator, Fractals, and multiple moving averages (EMA, SMA, SMMA, LWMA). This is the advanced market data tool — use when the user wants technical analysis data.",
        "category": "mt5_market_data",
        "tags": ["mt5", "metatrader", "indicators", "RSI", "MACD", "bollinger", "ATR", "stochastic", "ichimoku", "EMA", "SMA", "technical analysis", "oscillator"],
        "examples": [
            "get BTCUSDz with RSI and MACD",
            "MT5 EURUSD with bollinger bands",
            "metatrader data with EMA 20 and 50",
            "MT5 candles with ATR and stochastic",
            "show XAUUSD with ichimoku cloud",
            "MT5 data with multiple indicators",
            "get MT5 RSI for gold",
            "technical analysis data from MT5",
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
    },
    {
        "name": "mt5_get_chart_image",
        "description": "Generate a Japanese candlestick chart as a PNG image from MetaTrader 5 data. Supports moving averages, support/resistance levels, volume, order blocks, and position drawing with entry/SL/TP visualization. Data comes directly from your MT5 terminal via the EA bridge. Symbol names are CASE-SENSITIVE.",
        "category": "mt5_market_data",
        "tags": ["mt5", "metatrader", "chart", "image", "candlestick", "visual", "analysis", "trade visualization"],
        "examples": [
            "show me an MT5 chart of BTCUSDz",
            "generate MT5 EURUSD chart",
            "MT5 candlestick chart",
            "metatrader chart image",
            "visualize my MT5 trade",
            "draw MT5 chart with position",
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
    },
    {
        "name": "mt5_trade",
        "description": "Execute trading actions on MetaTrader 5 — open new market positions (BUY, SELL) and place pending orders (BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP). Full MT5 trade execution via the EA bridge. Symbol names are CASE-SENSITIVE.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "trade", "buy", "sell", "order", "execute", "open position", "pending order", "limit", "stop"],
        "examples": [
            "buy BTCUSDz on MT5",
            "MT5 sell EURUSD 0.1 lot",
            "place MT5 buy limit order",
            "open sell stop on metatrader",
            "MT5 buy 0.01 lots with SL and TP",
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
    },
    {
        "name": "mt5_close_positions",
        "description": "Close positions on MetaTrader 5 — close a single position by ticket, close all positions, close only losing positions, or close only profitable positions. Filter by symbol optionally.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "close", "exit", "close all", "close loss", "close profit", "position management"],
        "examples": [
            "close all MT5 positions",
            "MT5 close losing trades",
            "close profitable positions on metatrader",
            "close my BTCUSDz position",
            "MT5 close all losses",
            "exit all MT5 trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "action": {"type": "str", "required": True, "description": "CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT"},
            "symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive). ALL or omit for all."},
            "ticket": {"type": "str", "required": False, "description": "Position ticket ID for single close"},
        },
    },
    {
        "name": "mt5_modify_position",
        "description": "Modify positions and pending orders on MetaTrader 5 — change stop loss, take profit, break even, trailing stop, or modify/delete pending orders.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "modify", "stop loss", "take profit", "break even", "trailing stop", "delete order", "SL", "TP"],
        "examples": [
            "MT5 set stop loss",
            "change take profit on metatrader",
            "MT5 break even all positions",
            "set trailing stop on MT5",
            "delete pending order on metatrader",
            "modify MT5 order price",
            "move SL to break even on MT5",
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
    },
    {
        "name": "mt5_get_positions",
        "description": "Get all currently OPEN (running) positions from MetaTrader 5. Returns details including symbol, direction, volume, entry price, current price, profit, SL, TP. Optionally filter by symbol.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "positions", "open", "running", "active trades", "current positions"],
        "examples": [
            "show my open MT5 positions",
            "what's running on metatrader",
            "MT5 active trades",
            "my current MT5 positions",
            "show open positions for BTCUSDz",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_running": {"type": "str", "required": True, "description": "Always 'true' — returns running positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
    },
    {
        "name": "mt5_get_pending_orders",
        "description": "Get all PENDING orders from MetaTrader 5 — buy limits, sell limits, buy stops, sell stops. These are orders waiting to be triggered at a specific price.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "pending", "limit orders", "stop orders", "waiting", "queued"],
        "examples": [
            "show my MT5 pending orders",
            "metatrader pending limit orders",
            "MT5 orders waiting to trigger",
            "list my pending MT5 orders",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_pending": {"type": "str", "required": True, "description": "Always 'true' — returns pending orders"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
    },
    {
        "name": "mt5_get_profitable_orders",
        "description": "Get only PROFITABLE open positions from MetaTrader 5. Shows positions that are currently in the green. Useful for reviewing winners, setting break-even, or taking partial profits.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "profitable", "winners", "green", "in profit", "positive"],
        "examples": [
            "show my winning MT5 trades",
            "MT5 profitable positions",
            "which metatrader trades are in profit",
            "MT5 green trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_profit": {"type": "str", "required": True, "description": "Always 'true' — returns profitable positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
    },
    {
        "name": "mt5_get_losing_orders",
        "description": "Get only LOSING open positions from MetaTrader 5. Shows positions that are currently in the red. Useful for risk review, deciding what to close, or cutting losses.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "losing", "losers", "red", "in loss", "negative", "drawdown"],
        "examples": [
            "show my losing MT5 trades",
            "MT5 positions in the red",
            "which metatrader trades are losing",
            "MT5 losing positions",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "filter_loss": {"type": "str", "required": True, "description": "Always 'true' — returns losing positions"},
            "filter_symbol": {"type": "str", "required": False, "description": "Filter by symbol (case-sensitive)"},
        },
    },
    {
        "name": "mt5_get_orders",
        "description": "Get orders from MetaTrader 5 with flexible filters. Supports combined filters: running, pending, closed, profit, loss, symbol, comment. Use this for custom combined queries. For simple queries, use the specific tools (mt5_get_positions, mt5_get_pending_orders, etc.).",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "orders", "filter", "all orders", "combined", "custom query"],
        "examples": [
            "show all my MT5 orders",
            "MT5 closed orders",
            "metatrader orders with custom filters",
            "MT5 orders filtered by comment",
            "all MT5 order data",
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
    },
    {
        "name": "mt5_get_trade_history",
        "description": "Get trade history from MetaTrader 5 — recently filled/closed trades with timestamps, entry/exit prices, profit, and trade details.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "history", "trades", "past", "filled", "results", "closed trades"],
        "examples": [
            "MT5 trade history",
            "metatrader trades today",
            "MT5 recent trades",
            "last 10 MT5 trades",
            "MT5 trading results",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "history": {"type": "str", "required": True, "description": "Time filter: today, last-hour, last-10, last-20, last-7days, last-30days"},
        },
    },
    {
        "name": "mt5_get_profit_summary",
        "description": "Get profit/loss summary from MetaTrader 5 for a time period — today, this week, this month, last 7 days, last 30 days. Returns total P&L, trade count, and performance breakdown.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "profit", "loss", "summary", "pnl", "performance", "P&L"],
        "examples": [
            "MT5 profit today",
            "metatrader weekly P&L",
            "MT5 monthly performance",
            "am I profitable on MT5",
            "MT5 trading results this month",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "profit": {"type": "str", "required": True, "description": "Period: today, last-hour, this-week, this-month, last-7days, last-30days"},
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
