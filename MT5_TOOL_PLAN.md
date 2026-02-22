# MT5 Tool Audit & Plan — Make Everything Smart

## Current State Summary

| Layer | What Exists | Count |
|-------|-------------|-------|
| **PHP order-api.php** | The original source of truth for ALL MT5 trading actions | 17 actions + history + profit + order filters |
| **Python API** (mt5_order_routes.py) | Full 1:1 port of the PHP — ALL actions, history, profit, filters work | ✅ Complete |
| **Python API** (mt5_routes.py) | Market data with 30+ indicators | ✅ Complete |
| **Python API** (mt5_chart_routes.py) | Chart image generation | ✅ Complete |
| **MT5 MCP Server** (mt5_mcp_server.py) | 13 tools | ⚠️ Missing `mt5_get_account_details` |
| **MT5 TMP Seed** (mt5_tmp_seed_tools.py) | 13 tools, 160 vectors | ⚠️ Missing account/balance tool, examples overlap badly |
| **TradeLocker MCP** (mcp_server.py) | 19 tools | ✅ Complete |
| **TradeLocker TMP Seed** (tmp_seed_tools.py) | 19 tools, 141 vectors | ⚠️ Example overlap between tools |

---

## PHP order-api.php — Full Capability Map

### Trading Actions (via `?action=`)
| Action | What It Does |
|--------|-------------|
| `BUY` | Open buy position at market price |
| `SELL` | Open sell position at market price |
| `BUY_LIMIT` | Place buy limit order (buy at lower price) |
| `SELL_LIMIT` | Place sell limit order (sell at higher price) |
| `BUY_STOP` | Place buy stop order (buy at higher price) |
| `SELL_STOP` | Place sell stop order (sell at lower price) |
| `CLOSE` | Close single position by ticket or symbol |
| `CLOSE_ALL` | Close all open positions |
| `CLOSE_LOSS` | Close only losing positions |
| `CLOSE_PROFIT` | Close only profitable positions |
| `BREAK_EVEN` | Move SL to entry price (single position) |
| `BREAK_EVEN_ALL` | Move SL to entry on all positions |
| `MODIFY_TP` | Change take profit price |
| `MODIFY_SL` | Change stop loss price |
| `DELETE_ORDER` | Delete a pending order |
| `DELETE_ALL_ORDERS` | Delete all pending orders |
| `TRAIL_SL` | Set trailing stop loss by points |

### Order Filters (via `?filter_*=true`)
| Filter | What It Returns |
|--------|----------------|
| `filter_running=true` | Open/running positions |
| `filter_pending=true` | Pending orders (limits/stops) |
| `filter_closed=true` | Closed orders |
| `filter_profit=true` | Only profitable positions |
| `filter_loss=true` | Only losing positions |
| `filter_symbol=EURUSD` | Filter any above by symbol |
| `filter_comment=mybot` | Filter by order comment |

### History (via `?history=`)
| Period | Example |
|--------|---------|
| `today` | `?api_key=KEY&history=today` |
| `last-hour` | `?api_key=KEY&history=last-hour` |
| `last-10` | `?api_key=KEY&history=last-10` |
| `last-20` | `?api_key=KEY&history=last-20` |
| `last-7days` | `?api_key=KEY&history=last-7days` |
| `last-30days` | `?api_key=KEY&history=last-30days` |

### Profit Summary (via `?profit=`)
| Period | Example |
|--------|---------|
| `today` | `?api_key=KEY&profit=today` |
| `last-hour` | `?api_key=KEY&profit=last-hour` |
| `this-week` | `?api_key=KEY&profit=this-week` |
| `this-month` | `?api_key=KEY&profit=this-month` |
| `last-7days` | `?api_key=KEY&profit=last-7days` |
| `last-30days` | `?api_key=KEY&profit=last-30days` |

---

## WHAT'S MISSING — Gap Analysis

### ❌ No `mt5_get_account_details` tool
- "my balance", "how much money do I have", "what is my equity" — **no tool exists** for this on MT5
- The profit summary shows P&L but NOT balance/equity/margin
- The MT5 EA bridge would need to support an `account_info` request type to return balance, equity, margin, free margin
- **HOWEVER** — the PHP api does NOT support this either. The EA bridge has no `account_info` request type
- **DECISION**: We cannot add this without modifying the EA. For now, we should make the TMP smart enough that "my balance" returns the CLOSEST useful tool (profit summary or positions list) with a clear note

### ⚠️ TMP Examples Overlap — Causing Wrong Tool Ranking
Current problems with "my balance" returning positions instead of profit summary:
- `mt5_get_positions` has examples like "what's my exposure" which is close to "balance"
- `mt5_get_profit_summary` should be the closest match but its examples don't include "balance" words
- `mt5_get_losing_orders` has "drawdown" which embeds near "balance"

---

## COMPLETE TOOL LIST — What Should Exist in MCP + TMP

### MT5 MCP Tools (13 → 13, no new tools needed since API doesn't support account_info)

| # | Tool Name | API Endpoint | Description | Status |
|---|-----------|-------------|-------------|--------|
| 1 | `mt5_get_market_data` | `/api/mt5/market-data-api` | Get OHLCV price data | ✅ MCP ✅ TMP |
| 2 | `mt5_get_market_data_with_indicators` | `/api/mt5/market-data-api` | Get price data WITH RSI, MACD, BB, etc. | ✅ MCP ✅ TMP |
| 3 | `mt5_get_chart_image` | `/api/mt5/chart-image` | Generate candlestick PNG chart | ✅ MCP ✅ TMP |
| 4 | `mt5_trade` | `/api/mt5/order-api` | Open trades (BUY, SELL, limits, stops) | ✅ MCP ✅ TMP |
| 5 | `mt5_close_positions` | `/api/mt5/order-api` | Close trades (CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT) | ✅ MCP ✅ TMP |
| 6 | `mt5_modify_position` | `/api/mt5/order-api` | Modify SL/TP, break even, trailing, delete orders | ✅ MCP ✅ TMP |
| 7 | `mt5_get_positions` | `/api/mt5/order-api` | Get open/running positions | ✅ MCP ✅ TMP |
| 8 | `mt5_get_pending_orders` | `/api/mt5/order-api` | Get pending limit/stop orders | ✅ MCP ✅ TMP |
| 9 | `mt5_get_profitable_orders` | `/api/mt5/order-api` | Get only winning positions | ✅ MCP ✅ TMP |
| 10 | `mt5_get_losing_orders` | `/api/mt5/order-api` | Get only losing positions | ✅ MCP ✅ TMP |
| 11 | `mt5_get_orders` | `/api/mt5/order-api` | Get orders with combined flexible filters | ✅ MCP ✅ TMP |
| 12 | `mt5_get_trade_history` | `/api/mt5/order-api` | Get closed/filled trade history | ✅ MCP ✅ TMP |
| 13 | `mt5_get_profit_summary` | `/api/mt5/order-api` | Get P&L summary (balance, profit, performance) | ✅ MCP ✅ TMP |

### TradeLocker MCP Tools (19 total)

| # | Tool Name | API Endpoint | Description | Status |
|---|-----------|-------------|-------------|--------|
| 1 | `list_my_accounts` | `/api/accounts/resolve` | List accounts with nicknames, IDs, balances | ✅ MCP ✅ TMP |
| 2 | `get_synced_accounts` | `/users/{uid}/tradelocker/accounts` | Get synced broker connections | ✅ MCP ✅ TMP |
| 3 | `add_tradelocker_credentials` | `/users/{uid}/tradelocker/credentials` | Connect a broker | ✅ MCP ✅ TMP |
| 4 | `refresh_tradelocker_credentials` | `/users/{uid}/tradelocker/credentials/{cid}/refresh` | Refresh broker tokens | ✅ MCP ✅ TMP |
| 5 | `get_instruments` | `/api/instruments` | List tradeable symbols | ✅ MCP ✅ TMP |
| 6 | `get_account_details` | `/api/account-details` | Get balance, equity, margin, free margin, P&L | ✅ MCP ✅ TMP |
| 7 | `get_market_data` | `/api/market-data` | Get OHLCV candles, S&R, MAs | ✅ MCP ✅ TMP |
| 8 | `get_chart_image` | `/api/chart-image` | Generate candlestick PNG chart | ✅ MCP ✅ TMP |
| 9 | `get_orders` | `/api/orders` | Get pending orders | ✅ MCP ✅ TMP |
| 10 | `get_orders_history` | `/api/orders-history` | Get filled/cancelled order history | ✅ MCP ✅ TMP |
| 11 | `get_positions` | `/api/positions` | Get open positions | ✅ MCP ✅ TMP |
| 12 | `trade` | `/api/trade` | Execute trades — buy, sell, close, modify | ✅ MCP ✅ TMP |
| 13 | `get_trade_history` | `/api/trade` | Get recent trade history | ✅ MCP ✅ TMP |
| 14 | `get_profit_summary` | `/api/trade` | Get P&L summary by period | ✅ MCP ✅ TMP |
| 15 | `get_economic_news` | `/api/news` | Get economic calendar events | ✅ MCP ✅ TMP |
| 16 | `save_economic_news` | `/api/news/save` | Save events to database | ✅ MCP ✅ TMP |
| 17 | `scrape_webpage` | `/api/scrape` | Scrape URL for content | ✅ MCP ✅ TMP |
| 18 | `get_system_health` | `/api/system-health` | Check API health | ✅ MCP ✅ TMP |
| 19 | `get_smart_updater_status` | `/api/smart-updater/status` | Updater scheduler status | ✅ MCP ✅ TMP |

---

## TMP EXAMPLES REWRITE — Sharp, Non-Overlapping

The key problem: **examples between tools bleed into each other's domain**. Each tool's examples must be UNIQUE to what only THAT tool does. No shared vocabulary.

### MT5 TMP — 13 Tools with Clean Examples & Tags

#### 1. `mt5_get_market_data`
- **Tags**: `price, quote, market, candles, OHLCV, current price, what is trading at, how much is, look up price`
- **Examples** (ONLY price/data queries):
  - "what is the price of EURUSD"
  - "how much is gold right now"
  - "check the current price of bitcoin"
  - "show me EURUSD market data"
  - "what is XAUUSD trading at"
  - "pull up the price"
  - "see the price of gold"
  - "get MT5 candle data"
  - "last 7 days of EURUSD"
  - "what's the closing price"

#### 2. `mt5_get_market_data_with_indicators`
- **Tags**: `RSI, MACD, bollinger, ATR, stochastic, ichimoku, EMA, SMA, indicators, technical analysis, overbought, oversold`
- **Examples** (ONLY indicator/TA queries):
  - "what's the RSI on EURUSD"
  - "show me MACD for gold"
  - "is EURUSD overbought"
  - "bollinger bands for XAUUSD"
  - "EMA 20 and 50 on EURUSD"
  - "technical analysis on bitcoin"
  - "stochastic oscillator for gold"
  - "ichimoku cloud on EURUSD"
  - "what do the indicators say"
  - "show ATR for XAUUSD"

#### 3. `mt5_get_chart_image`
- **Tags**: `chart, image, picture, visual, draw, plot, candlestick chart, screenshot, graph`
- **Examples** (ONLY visual/chart requests):
  - "show me a chart of EURUSD"
  - "draw a chart for gold"
  - "I want to see a picture of the market"
  - "generate a candlestick chart"
  - "plot EURUSD for me"
  - "visualize the price action"
  - "chart image for XAUUSD"
  - "draw my trade on a chart"
  - "let me see what gold looks like"
  - "screenshot of the chart"

#### 4. `mt5_trade`
- **Tags**: `buy, sell, open trade, place order, execute, enter position, go long, go short, limit order, stop order`
- **Examples** (ONLY opening new trades):
  - "buy EURUSD"
  - "sell gold"
  - "open a buy on bitcoin"
  - "go long on EURUSD"
  - "go short on XAUUSD"
  - "buy 0.1 lots of EURUSD"
  - "place a buy limit order"
  - "place a sell stop order"
  - "enter a position on gold"
  - "execute a buy trade"

#### 5. `mt5_close_positions`
- **Tags**: `close, exit, shut down, get out, close all, close losses, close winners, take profit`
- **Examples** (ONLY closing trades):
  - "close all my trades"
  - "close everything"
  - "get me out of all positions"
  - "close my losing trades"
  - "cut my losses"
  - "take profit on all trades"
  - "close my EURUSD position"
  - "exit all trades"
  - "shut down all positions"
  - "close the winners"

#### 6. `mt5_modify_position`
- **Tags**: `modify, change, adjust, stop loss, take profit, break even, trailing stop, move SL, move TP, protect, secure, delete order`
- **Examples** (ONLY modifying existing trades):
  - "set a stop loss"
  - "change my take profit"
  - "move stop loss to break even"
  - "break even on all trades"
  - "add a trailing stop"
  - "move my SL to 1.0500"
  - "change TP to 2000"
  - "delete my pending order"
  - "protect my trade"
  - "secure my profits"

#### 7. `mt5_get_positions`
- **Tags**: `open positions, running trades, active trades, what am I holding, current trades, what's open, exposure`
- **Examples** (ONLY viewing open positions):
  - "what trades do I have open"
  - "show my open positions"
  - "what's running right now"
  - "do I have any trades open"
  - "what am I holding"
  - "my current trades"
  - "any active trades"
  - "what is my exposure"
  - "show running positions"
  - "list my open trades"

#### 8. `mt5_get_pending_orders`
- **Tags**: `pending orders, limit orders, stop orders, waiting, queued, unfilled, not triggered`
- **Examples** (ONLY pending/waiting orders):
  - "do I have any pending orders"
  - "show my pending orders"
  - "any limit orders waiting"
  - "what orders haven't triggered yet"
  - "orders waiting to fill"
  - "check my pending trades"
  - "any buy limits or sell stops"
  - "unfilled orders"
  - "queued orders"
  - "what's pending"

#### 9. `mt5_get_profitable_orders`
- **Tags**: `profitable, winners, green, making money, positive, in profit, winning trades`
- **Examples** (ONLY checking winners):
  - "which trades are winning"
  - "show my profitable positions"
  - "what's in the green"
  - "which trades are making money"
  - "show me my winners"
  - "what positions are in profit"
  - "my green trades"
  - "any winning positions"
  - "which trades are up"
  - "show positive trades"

#### 10. `mt5_get_losing_orders`
- **Tags**: `losing, losers, red, underwater, negative, in loss, losing trades, bleeding, drawdown on positions`
- **Examples** (ONLY checking losers):
  - "which trades are losing"
  - "show me what's in the red"
  - "what positions are losing money"
  - "am I losing on anything"
  - "show my losing trades"
  - "what's underwater"
  - "which trades are down"
  - "any trades in the red"
  - "show negative positions"
  - "which trades should I worry about"

#### 11. `mt5_get_orders`
- **Tags**: `all orders, combined filter, full order report, custom query, multi-filter, everything, closed orders`
- **Examples** (ONLY complex/combined queries):
  - "show me all my orders"
  - "list everything on MT5"
  - "show closed orders"
  - "filter orders by symbol"
  - "full order report"
  - "show orders with this comment"
  - "give me a complete view"
  - "orders filtered by EURUSD"
  - "show all types of orders"
  - "combined order query"

#### 12. `mt5_get_trade_history`
- **Tags**: `history, past trades, closed trades, recent trades, what did I trade, filled, activity log, trade log`
- **Examples** (ONLY past/closed trade queries):
  - "show my trade history"
  - "what did I trade today"
  - "my recent trades"
  - "show me my last 10 trades"
  - "what trades have I closed"
  - "trading history this week"
  - "what happened with my trades"
  - "how many trades did I take today"
  - "show me what I've been trading"
  - "past trades"

#### 13. `mt5_get_profit_summary`
- **Tags**: `profit, loss, P&L, performance, balance, how much made, how much lost, am I profitable, making money overall, account performance, results, how am I doing, my money`
- **Examples** (P&L AND balance/money questions):
  - "what is my balance"
  - "how much money did I make today"
  - "am I profitable"
  - "what's my P&L"
  - "how am I doing this week"
  - "how much money do I have"
  - "my profit today"
  - "did I make or lose money"
  - "show my trading performance"
  - "what's my total profit"
  - "how much have I lost"
  - "my balance and profit"
  - "account performance report"
  - "am I making money or losing"

---

### TradeLocker TMP — 19 Tools with Clean Examples & Tags

#### 1. `list_my_accounts`
- **Tags**: `accounts, list, broker, discover, which accounts, connected accounts`
- **Examples** (ONLY account listing/discovery):
  - "show me my accounts"
  - "what accounts do I have"
  - "list trading accounts"
  - "which brokers are connected"
  - "how many accounts do I have"
  - "show my broker accounts"

#### 2. `get_synced_accounts`
- **Tags**: `synced, credentials, tradelocker connections, broker details, login info`
- **Examples** (ONLY sync/credential details):
  - "show synced accounts"
  - "which brokers are synced"
  - "get my tradelocker credentials"
  - "show broker connection details"

#### 3. `add_tradelocker_credentials`
- **Tags**: `connect broker, authenticate, login, add account, setup broker`
- **Examples** (ONLY connecting/adding):
  - "connect my broker"
  - "add tradelocker account"
  - "login to tradelocker"
  - "authenticate broker"

#### 4. `refresh_tradelocker_credentials`
- **Tags**: `refresh tokens, re-authenticate, expired, renew, reconnect`
- **Examples** (ONLY refreshing):
  - "refresh my tokens"
  - "re-authenticate broker"
  - "tokens expired"
  - "refresh credentials"

#### 5. `get_instruments`
- **Tags**: `instruments, symbols, pairs, what can I trade, available, search symbol, find pair`
- **Examples** (ONLY symbol discovery):
  - "what symbols can I trade"
  - "show available instruments"
  - "search for EUR pairs"
  - "find BTC symbol"
  - "list forex pairs"
  - "what crypto is available"

#### 6. `get_account_details`
- **Tags**: `balance, equity, margin, free margin, account state, how much money, funds, unrealised P&L, my money, account balance`
- **Examples** (balance/equity/margin — THE money tool):
  - "what is my balance"
  - "how much money do I have"
  - "show my account balance"
  - "what is my equity"
  - "how much margin do I have"
  - "free margin available"
  - "check my account"
  - "show unrealised P&L"
  - "how much are my funds"
  - "my balance"
  - "account details"

#### 7. `get_market_data`
- **Tags**: `price, quote, candles, OHLCV, market data, current price, what is trading at, how much is`
- **Examples** (ONLY price/data):
  - "what is the price of EURUSD"
  - "how much is gold"
  - "check EURUSD price"
  - "show me the market"
  - "current price of bitcoin"
  - "EURUSD candle data"
  - "last 7 days of gold"
  - "support and resistance levels"

#### 8. `get_chart_image`
- **Tags**: `chart, image, picture, visual, draw, plot, candlestick, graph, screenshot`
- **Examples** (ONLY visual):
  - "show me a chart"
  - "draw a chart for EURUSD"
  - "I want to see the chart"
  - "generate a candlestick chart"
  - "visualize my trade"
  - "picture of the market"
  - "chart with my position drawn"
  - "plot gold for me"

#### 9. `get_orders`
- **Tags**: `pending orders, active orders, limit orders, stop orders, unfilled`
- **Examples** (ONLY pending orders):
  - "show my orders"
  - "any pending orders"
  - "list active orders"
  - "what orders do I have open"

#### 10. `get_orders_history`
- **Tags**: `order history, filled orders, cancelled, rejected, past orders`
- **Examples** (ONLY order history):
  - "show order history"
  - "past orders"
  - "what orders were filled"
  - "show cancelled orders"

#### 11. `get_positions`
- **Tags**: `open positions, running trades, active trades, holding, current trades, exposure, what's open`
- **Examples** (ONLY open positions):
  - "what trades do I have open"
  - "show my positions"
  - "what am I holding"
  - "any open trades"
  - "what's running"
  - "current exposure"
  - "am I in any positions"

#### 12. `trade`
- **Tags**: `buy, sell, close, open trade, execute, place order, go long, go short, close position, stop loss, take profit, modify`
- **Examples** (ONLY executing actions):
  - "buy EURUSD"
  - "sell gold"
  - "close all positions"
  - "close my losing trades"
  - "set stop loss"
  - "change take profit"
  - "place a limit order"
  - "go long on EURUSD"
  - "go short on gold"
  - "break even on my trades"

#### 13. `get_trade_history`
- **Tags**: `trade history, past trades, recent trades, filled trades, what did I trade, closed trades, activity`
- **Examples** (ONLY past trades):
  - "show my trade history"
  - "what did I trade today"
  - "my recent trades"
  - "last 10 trades"
  - "what trades did I close"
  - "how many trades today"

#### 14. `get_profit_summary`
- **Tags**: `profit, loss, P&L, performance, making money, how am I doing, results, profitable, total profit`
- **Examples** (ONLY P&L performance):
  - "how much money did I make today"
  - "am I profitable"
  - "what's my P&L"
  - "how am I doing this week"
  - "did I make or lose money"
  - "my profit today"
  - "show my performance"
  - "total profit this month"

#### 15. `get_economic_news`
- **Tags**: `news, economic, calendar, events, NFP, CPI, FOMC, interest rate, upcoming, market news`
- **Examples** (ONLY news/events):
  - "any news today"
  - "upcoming economic events"
  - "high impact news this week"
  - "any USD news"
  - "when is NFP"
  - "FOMC meeting date"
  - "what economic data is coming"
  - "news that could affect my trades"
  - "what's happening in the economy"

#### 16. `save_economic_news`
- **Tags**: `save news, store events, download calendar, database`
- **Examples** (ONLY saving):
  - "save economic events"
  - "store news data"
  - "download economic calendar"

#### 17. `scrape_webpage`
- **Tags**: `scrape, web, URL, fetch, extract, browse, read website, article`
- **Examples** (ONLY web scraping):
  - "scrape this URL"
  - "get content from webpage"
  - "read a website"
  - "extract text from page"
  - "fetch article content"

#### 18. `get_system_health`
- **Tags**: `health, status, diagnostics, server, API status, errors, uptime`
- **Examples** (ONLY system health):
  - "is the system healthy"
  - "check API status"
  - "system diagnostics"
  - "server health"
  - "any errors"

#### 19. `get_smart_updater_status`
- **Tags**: `updater, smart updater, scheduler, event updater`
- **Examples** (ONLY updater status):
  - "is the updater running"
  - "smart updater status"
  - "event updater health"

---

## KEY FIXES NEEDED

### Fix 1: "my balance" on MT5
- MT5 has NO account info API (the EA bridge doesn't support it)
- SOLUTION: Add "balance" and "money" examples to `mt5_get_profit_summary` since that's the closest tool
- Also add "my balance" example explicitly — it shows realized P&L which is the best answer

### Fix 2: Examples must NOT overlap between tools
- Each tool's examples must use vocabulary UNIQUE to that tool
- "positions" words → ONLY `mt5_get_positions`
- "losing/red" words → ONLY `mt5_get_losing_orders`
- "profitable/green/winners" → ONLY `mt5_get_profitable_orders`
- "buy/sell/trade" → ONLY `mt5_trade`
- "close/exit" → ONLY `mt5_close_positions`
- "balance/money/P&L/profit" → ONLY `mt5_get_profit_summary` (on MT5) or `get_account_details` (on TradeLocker)

### Fix 3: TradeLocker "my balance" overlap
- Currently BOTH `list_my_accounts` and `get_account_details` claim "what is my balance"
- SOLUTION: Remove "balance" from `list_my_accounts` — that tool is for LISTING accounts, not checking money
- `get_account_details` is THE balance tool

---

## EXECUTION PLAN

1. **Rewrite `mt5_tmp_seed_tools.py`** — all 13 tools with clean, non-overlapping examples
2. **Rewrite `tmp_seed_tools.py`** — all 19 TradeLocker tools with clean, non-overlapping examples
3. **No MCP changes needed** — MCP tools are complete (13 MT5 + 19 TradeLocker)
4. **No Python API changes needed** — routes are complete (1:1 port of PHP)
5. **Deploy**: git push → server pull → restart → re-seed both TMPs
6. **Test**: "my balance", "buy EURUSD", "show my positions", "close all trades", etc.
