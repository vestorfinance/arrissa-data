# MT5 Market Data API — Parameter/Value Mapping (Authoritative)

This table lists every parameter for the MT5 Market Data API, with valid values, requirements, and format, based on the PHP API source (`mt5-market-data-api.php`).

| Parameter         | Required | Valid Values / Format                                                                 | Description                                                                                       |
|-------------------|----------|-------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| api_key           | Yes      | string                                                                              | Your Arrissa API key                                                                              |
| symbol            | Yes      | [A-Za-z0-9._-]{1,20}                                                                | MT5 symbol (case-sensitive, e.g. BTCUSDz, EURUSDm, XAUUSDz)                                      |
| timeframe         | No*      | M1, M5, M15, M30, H1, H4, D1, W1, MN1                                               | Candle timeframe. Required in legacy mode.                                                        |
| count             | No*      | 1–5000                                                                              | Number of bars. Mutually exclusive with rangeType. Required in legacy mode.                       |
| rangeType         | No*      | last-X-minutes (X=1–1440), last-hour, last-6-hours, last-12-hours, last-48-hours,    | Time period. Mutually exclusive with count. Required in expanded mode.                            |
|                   |          | last-3-days, last-4-days, last-5-days, last-7-days, last-14-days, last-30-days,      |                                                                                                   |
|                   |          | today, yesterday, this-week, last-week, this-month, last-month, last-3-months,       |                                                                                                   |
|                   |          | last-6-months, this-year, last-12-months, future                                     |                                                                                                   |
| dataField / data  | No       | open, high, low, close, volume                                                      | Return only this field as array.                                                                  |
| volume / candle-volume / candlevolume | No | true, false, 1, 0                                                         | Include tick volume in each candle. Any of these three params enables volume.                     |
| pretend_date      | No       | YYYY-MM-DD (valid date)                                                             | Simulate a different date (for backtesting). Must be used with pretend_time.                      |
| pretend_time      | No       | HH:MM (24h, valid time)                                                             | Simulate a different time (for backtesting). Must be used with pretend_date.                      |
| rsi               | No       | integer (e.g. 14)                                                                   | RSI period                                                                                       |
| macd              | No       | fast,slow,signal (e.g. 12,26,9)                                                     | MACD parameters                                                                                   |
| bb                | No       | period,shift,deviation (e.g. 20,0,2.0)                                              | Bollinger Bands parameters                                                                        |
| atr               | No       | integer (e.g. 14)                                                                   | ATR period                                                                                       |
| stoch             | No       | k,d,slowing (e.g. 5,3,3)                                                            | Stochastic parameters                                                                            |
| ichimoku          | No       | tenkan,kijun,senkou (e.g. 9,26,52)                                                  | Ichimoku parameters                                                                              |
| sar               | No       | step,maximum (e.g. 0.02,0.2)                                                        | Parabolic SAR parameters                                                                         |
| cci               | No       | integer (e.g. 14)                                                                   | CCI period                                                                                       |
| ma_X, ema_X, sma_X, smma_X, lwma_X | No | type,period or period (e.g. e,20 or 20)                                 | Multiple moving averages. X=1–10. type: e=EMA, s=SMA, sm=SMMA, l=LWMA.                            |
| obv               | No       | 0, 1                                                                                | OBV volume type: 0=tick, 1=real                                                                  |
| fractals, ac, ao  | No       | (no value)                                                                          | Bill Williams indicators (present = enabled)                                                      |
| momentum          | No       | integer (e.g. 14)                                                                   | Momentum period                                                                                  |
| envelopes         | No       | period,deviation (e.g. 14,0.1)                                                       | Envelopes parameters                                                                             |
| demarker          | No       | integer (e.g. 14)                                                                   | Demarker period                                                                                  |
| stddev            | No       | integer (e.g. 20)                                                                   | Standard deviation period                                                                        |
| alligator         | No       | jaw,teeth,lips (e.g. 13,8,5)                                                        | Alligator parameters                                                                             |
| filter_running    | No       | true                                                                                | (for order/position queries, not market data)                                                     |
| filter_pending    | No       | true                                                                                | (for order/position queries, not market data)                                                     |
| filter_closed     | No       | true                                                                                | (for order/position queries, not market data)                                                     |
| filter_profit     | No       | true                                                                                | (for order/position queries, not market data)                                                     |
| filter_loss       | No       | true                                                                                | (for order/position queries, not market data)                                                     |
| filter_symbol     | No       | string                                                                              | (for order/position queries, not market data)                                                     |
| filter_comment    | No       | string                                                                              | (for order/position queries, not market data)                                                     |

**Notes:**
- *Legacy mode*: Requires `symbol`, `timeframe`, `count`.
- *Expanded mode*: Requires `symbol`, `rangeType`.
- `pretend_date` and `pretend_time` must be used together.
- Indicator parameters are optional and can be combined.
- Volume can be enabled by any of: `volume`, `candle-volume`, `candlevolume`.
- All parameter validation is enforced as per mt5-market-data-api.php.

---

This mapping is authoritative and should be used to update TMP seed files and tool discovery logic.
