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
        "description": "Get OHLCV candlestick bars for any MetaTrader 5 symbol. Data comes directly from your MT5 terminal via the EA bridge. Symbol names are CASE-SENSITIVE — use exactly the symbol name from your broker (e.g. BTCUSDz, EURUSDm, XAUUSDz).",
        "category": "mt5_market_data",
        "tags": ["mt5", "metatrader", "market data", "candles", "OHLCV", "price", "bars"],
        "examples": [
            "get MT5 price data for BTCUSDz",
            "show MT5 candles for EURUSD",
            "MT5 market data",
            "get metatrader data",
            "MT5 last 7 days XAUUSD",
            "metatrader 5 candles",
        ],
        "endpoint": "/api/mt5/market-data-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "symbol": {"type": "str", "required": True, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz, EURUSDm)"},
            "timeframe": {"type": "str", "required": False, "description": "Candle timeframe: M1, M5, M15, M30, H1, H4, D1, W1, MN1"},
            "count": {"type": "int", "required": False, "description": "Number of bars (1-5000). Mutually exclusive with rangeType"},
            "rangeType": {"type": "str", "required": False, "description": "Time period e.g. last-7-days, last-hour, today. Mutually exclusive with count"},
            "volume": {"type": "bool", "required": False, "description": "Include volume data"},
            "pretend_date": {"type": "str", "required": False, "description": "Simulate different date (YYYY-MM-DD)"},
            "pretend_time": {"type": "str", "required": False, "description": "Simulate different time (HH:MM)"},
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
        "description": "Execute trading actions on MetaTrader 5 — buy, sell, close positions, place pending orders, modify SL/TP, break even, trailing stop, delete orders. Full MT5 trade management via the EA bridge. Symbol names are CASE-SENSITIVE.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "trade", "buy", "sell", "close", "order", "stop loss", "take profit", "execute"],
        "examples": [
            "buy BTCUSDz on MT5",
            "MT5 sell EURUSD 0.1 lot",
            "close all MT5 positions",
            "MT5 set stop loss",
            "metatrader break even",
            "place MT5 limit order",
            "MT5 close losing trades",
        ],
        "endpoint": "/api/mt5/order-api",
        "method": "GET",
        "parameters": {
            "api_key": {"type": "str", "required": True, "description": "Your Arrissa API key"},
            "action": {"type": "str", "required": True, "description": "Trading action: BUY, SELL, BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP, CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT, MODIFY_TP, MODIFY_SL, BREAK_EVEN, BREAK_EVEN_ALL, TRAIL_SL, DELETE_ORDER, DELETE_ALL_ORDERS, MODIFY_ORDER"},
            "symbol": {"type": "str", "required": False, "description": "MT5 symbol — case-sensitive (e.g. BTCUSDz)"},
            "volume": {"type": "str", "required": False, "description": "Trade volume in lots (e.g. 0.01)"},
            "sl": {"type": "str", "required": False, "description": "Stop loss absolute price"},
            "tp": {"type": "str", "required": False, "description": "Take profit absolute price"},
            "price": {"type": "str", "required": False, "description": "Limit/stop order price"},
            "ticket": {"type": "str", "required": False, "description": "Position or order ID"},
            "new_value": {"type": "str", "required": False, "description": "New value for modifications"},
        },
    },
    {
        "name": "mt5_get_orders",
        "description": "Get orders from MetaTrader 5 with optional filters. Returns running, pending, closed orders with details. Symbol names are CASE-SENSITIVE.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "orders", "pending", "running", "closed", "positions"],
        "examples": [
            "show my MT5 orders",
            "MT5 pending orders",
            "metatrader open positions",
            "MT5 orders for BTCUSDz",
            "list MT5 active orders",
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
        "description": "Get trade history from MetaTrader 5 — recent filled trades with timestamps and results.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "history", "trades", "past", "filled", "results"],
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
        "description": "Get profit/loss summary from MetaTrader 5 for a time period — today, this week, this month, last 7 days, last 30 days.",
        "category": "mt5_trading",
        "tags": ["mt5", "metatrader", "profit", "loss", "summary", "pnl", "performance"],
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
