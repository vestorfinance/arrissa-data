# ── Arrissa Data · Copyright (c) 2026 Arrissa Pty Ltd ──
# https://arrissadata.com · https://arrissa.trade · @davidrichchild
# See LICENSE for attribution requirements.

"""
MT5 Chart Image API — Renders a candlestick PNG from MT5 market data.

Calls the MT5 Market Data API internally to fetch candles, then renders
a TradingView-style chart image via matplotlib/mplfinance.

Endpoint:  GET /api/mt5/chart-image?api_key=…&symbol=…&timeframe=…&count=…

Version: 1.1 (Python)
"""

import io
import os
import re
import json
import time
import logging
import traceback
from datetime import datetime, timezone

import requests as http_requests
from flask import Blueprint, request, jsonify, send_file

from app.config import API_KEY
from app.database import SessionLocal
from app.models.user import User

logger = logging.getLogger(__name__)

mt5_chart_bp = Blueprint("mt5_chart", __name__, url_prefix="/api/mt5")

VALID_TIMEFRAMES = {"M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Dedicated debug log file ────────────────────────────────────────────
CHART_DEBUG_FILE = os.path.join(BASE_DIR, "mt5-chart-debug.log")


def _chart_log(msg: str):
    """Write a timestamped line to the chart debug log. Always enabled."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    line = f"[{ts}] {msg}\n"
    try:
        with open(CHART_DEBUG_FILE, "a") as f:
            f.write(line)
            f.flush()
    except OSError:
        pass
    # Also emit to Flask logger for journalctl visibility
    logger.info(f"[CHART-DEBUG] {msg}")


# ═══════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════

def _authenticate(params: dict):
    api_key = params.get("api_key")
    if not api_key:
        return jsonify({"error": "Missing API key"}), 401
    if api_key == API_KEY:
        return None
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.api_key == api_key).first()
        if not user:
            return jsonify({"error": "Invalid API key"}), 401
    finally:
        db.close()
    return None


def _fetch_mt5_candles(api_key, symbol, timeframe, count=None, range_type=None,
                       volume=True, pretend_date=None, pretend_time=None):
    """
    Fetch candles by calling the Market Data API via HTTP using the user's
    configured base URL (site_url from settings).
    """
    # Resolve base URL from user's site_url setting
    base_url = "https://data.arrissadata.com"  # fallback
    if api_key:
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.api_key == api_key).first()
            if user and user.site_url:
                base_url = user.site_url.rstrip("/")
        except Exception:
            pass
        finally:
            db.close()

    url = f"{base_url}/api/mt5/market-data-api"
    params = {"api_key": api_key, "symbol": symbol}

    if timeframe:
        params["timeframe"] = timeframe
    if count is not None:
        params["count"] = int(count)
    if range_type:
        params["rangeType"] = range_type
    if volume:
        params["volume"] = "true"
    if pretend_date:
        params["pretend_date"] = pretend_date
    if pretend_time:
        params["pretend_time"] = pretend_time

    _chart_log(f"FETCH >>> GET {url}")
    _chart_log(f"FETCH >>> params: {json.dumps(params)}")

    try:
        resp = http_requests.get(url, params=params, timeout=250)
        _chart_log(f"FETCH <<< status={resp.status_code}, content-length={len(resp.content)}")
    except Exception as exc:
        _chart_log(f"FETCH <<< EXCEPTION: {exc}")
        _chart_log(traceback.format_exc())
        return None, f"Failed to reach market data API: {exc}"

    if resp.status_code != 200:
        body_preview = resp.text[:500]
        _chart_log(f"FETCH <<< non-200 body: {body_preview}")
        return None, f"Market data API returned {resp.status_code}: {body_preview}"

    try:
        data = resp.json()
    except Exception as exc:
        _chart_log(f"FETCH <<< JSON decode error: {exc}")
        return None, f"Market data API returned invalid JSON: {exc}"

    _chart_log(f"FETCH <<< JSON keys: {list(data.keys())}")

    # Extract candles — response is wrapped in vestor_data
    vestor = data.get("vestor_data", data)
    candles = vestor.get("candles", [])

    _chart_log(f"FETCH <<< candles count: {len(candles)}")
    if candles:
        _chart_log(f"FETCH <<< first candle: {json.dumps(candles[0])}")
        _chart_log(f"FETCH <<< last candle:  {json.dumps(candles[-1])}")

    if not candles:
        err_msg = vestor.get("error", "No candle data returned")
        _chart_log(f"FETCH <<< no candles, error: {err_msg}")
        return None, err_msg

    return candles, None


# ═══════════════════════════════════════════════════════════════════════════
#  GET /api/mt5/chart-image
# ═══════════════════════════════════════════════════════════════════════════

@mt5_chart_bp.route("/chart-image", methods=["GET"], strict_slashes=False)
def mt5_chart_image():
    _chart_log("=" * 70)
    _chart_log("REQUEST RECEIVED: /api/mt5/chart-image")
    _chart_log(f"REQUEST URL: {request.url}")
    _chart_log(f"REQUEST args: {dict(request.args)}")
    _chart_log(f"REQUEST remote_addr: {request.remote_addr}")

    try:
        return _mt5_chart_image_inner()
    except Exception as exc:
        _chart_log(f"UNHANDLED EXCEPTION: {exc}")
        _chart_log(traceback.format_exc())
        _chart_log("=" * 70)
        return jsonify({"error": f"Internal server error: {exc}"}), 500


def _mt5_chart_image_inner():
    import traceback as tb

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import matplotlib.ticker as mticker
        from matplotlib.patches import FancyBboxPatch, Rectangle
        from matplotlib.lines import Line2D
        import mplfinance as mpf
        import pandas as pd
        _chart_log("IMPORTS OK (matplotlib, mplfinance, pandas)")
    except Exception as exc:
        _chart_log(f"IMPORT FAILED: {exc}")
        return jsonify({"error": f"Server import error: {exc}"}), 500

    params = dict(request.args)

    # ── Auth ─────────────────────────────────────────────────────────────
    auth_err = _authenticate(params)
    if auth_err:
        _chart_log("AUTH FAILED — returning 401")
        return auth_err
    _chart_log("AUTH OK")

    # ── Required params ──────────────────────────────────────────────────
    symbol = params.get("symbol", "").strip().upper()
    timeframe = params.get("timeframe", "").strip().upper()
    if not symbol:
        return jsonify({"error": "Missing required parameter: symbol"}), 400
    if not timeframe:
        return jsonify({"error": "Missing required parameter: timeframe"}), 400
    if timeframe not in VALID_TIMEFRAMES:
        return jsonify({"error": f"Invalid timeframe. Valid: {', '.join(sorted(VALID_TIMEFRAMES))}"}), 400

    # ── Count / rangeType ────────────────────────────────────────────────
    count_raw = params.get("count", "").strip()
    range_type = params.get("rangeType", "").strip()

    if count_raw and range_type:
        return jsonify({"error": "Use either count or rangeType, not both"}), 400

    count = None
    if count_raw:
        try:
            count = int(count_raw)
            if count < 1 or count > 5000:
                return jsonify({"error": "count must be 1–5000"}), 400
        except ValueError:
            return jsonify({"error": "count must be an integer"}), 400
    elif not range_type:
        count = 100  # default

    # ── Chart rendering params ───────────────────────────────────────────
    width = max(400, min(int(params.get("width", "1200")), 3840))
    height = max(300, min(int(params.get("height", "700")), 2160))
    theme = params.get("theme", "dark").strip().lower()
    show_volume = params.get("volume", "").strip().lower() in ("true", "1", "yes")
    quarters_snr = params.get("quarters_s_n_r", "").strip().lower() in ("true", "1", "yes")
    order_blocks = params.get("order_blocks", "").strip().lower() in ("true", "1", "yes")

    # ── Moving averages ──────────────────────────────────────────────────
    ma_raw = params.get("ma", "").strip()
    ma_periods = []
    if ma_raw:
        for part in ma_raw.split(","):
            part = part.strip()
            if part:
                try:
                    p = int(part)
                    if 2 <= p <= 500:
                        ma_periods.append(p)
                except ValueError:
                    pass
    ma_periods = sorted(set(ma_periods))
    max_ma = max(ma_periods) if ma_periods else 0

    # ── Position drawing ─────────────────────────────────────────────────
    entry_raw = params.get("entry", "").strip()
    direction_raw = params.get("direction", "").strip().upper()
    sl_raw = params.get("sl", "").strip()
    tp_raw = params.get("tp", "").strip()
    sl_points_raw = params.get("sl_points", "").strip()
    tp_points_raw = params.get("tp_points", "").strip()

    draw_position = False
    pos_entry_type = None
    pos_entry_dt = None
    pos_sl_price = pos_tp_price = None
    pos_sl_points = pos_tp_points = None
    pos_direction = None

    _has_pos = entry_raw or direction_raw or sl_raw or tp_raw or sl_points_raw or tp_points_raw
    if _has_pos:
        if not entry_raw or not direction_raw:
            return jsonify({"error": "Position drawing requires entry and direction"}), 400
        if not sl_raw and not sl_points_raw:
            return jsonify({"error": "Position drawing requires sl or sl_points"}), 400
        if not tp_raw and not tp_points_raw:
            return jsonify({"error": "Position drawing requires tp or tp_points"}), 400
        if sl_raw and sl_points_raw:
            return jsonify({"error": "Provide either sl or sl_points, not both"}), 400
        if tp_raw and tp_points_raw:
            return jsonify({"error": "Provide either tp or tp_points, not both"}), 400
        if direction_raw not in ("LONG", "SHORT"):
            return jsonify({"error": "direction must be LONG or SHORT"}), 400
        try:
            if sl_raw:
                pos_sl_price = float(sl_raw)
                if pos_sl_price <= 0:
                    raise ValueError
            if tp_raw:
                pos_tp_price = float(tp_raw)
                if pos_tp_price <= 0:
                    raise ValueError
            if sl_points_raw:
                pos_sl_points = float(sl_points_raw)
                if pos_sl_points <= 0:
                    raise ValueError
            if tp_points_raw:
                pos_tp_points = float(tp_points_raw)
                if pos_tp_points <= 0:
                    raise ValueError
        except ValueError:
            return jsonify({"error": "sl, tp, sl_points, tp_points must be positive numbers"}), 400

        pos_direction = direction_raw
        draw_position = True
        if entry_raw.lower() == "market":
            pos_entry_type = "market"
        else:
            pos_entry_type = "datetime"
            try:
                pos_entry_dt = datetime.strptime(entry_raw, "%Y-%m-%d-%H:%M")
                pos_entry_dt = pos_entry_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                return jsonify({"error": "Invalid entry format. Use 'market' or 'YYYY-MM-DD-HH:MM'"}), 400

    # ── Inflate count for MA lookback ────────────────────────────────────
    requested_count = count
    if count is not None and max_ma > 0:
        count = count + max_ma - 1

    # ═════════════════════════════════════════════════════════════════════
    #  Fetch candles via HTTP call to Market Data API
    # ═════════════════════════════════════════════════════════════════════
    _chart_log(f"FETCHING candles: symbol={symbol} timeframe={timeframe} count={count} range_type={range_type}")
    api_key_val = params.get("api_key", "")
    candles, err = _fetch_mt5_candles(
        api_key=api_key_val,
        symbol=symbol,
        timeframe=timeframe,
        count=count,
        range_type=range_type,
        volume=True,
        pretend_date=params.get("pretend_date"),
        pretend_time=params.get("pretend_time"),
    )
    if err:
        _chart_log(f"FETCH ERROR: {err}")
        code = 504 if "Timeout" in err else 404
        return jsonify({"error": err}), code
    _chart_log(f"FETCH SUCCESS: {len(candles)} candles received")

    # ═════════════════════════════════════════════════════════════════════
    #  Build DataFrame
    # ═════════════════════════════════════════════════════════════════════
    _chart_log("PARSING candles into DataFrame...")
    dates = []
    opens = []
    highs = []
    lows = []
    closes = []
    volumes = []

    parse_errors = 0

    for c in candles:
        # Support multiple candle formats from the EA
        # Format 1: {"time": "Sat 2026.02.21 16:00", ...}   (MT5 EA with dayOfWeek)
        # Format 2: {"time": "2026.02.21 16:00", ...}       (MT5 EA without dayOfWeek)
        # Format 3: {"time": "2026-01-10 10:00:00", ...}    (ISO-ish)
        # Format 4: {"time": 1737507600, ...}               (unix timestamp)
        # Format 5: {"t": 1737507600000, "o": 1.1, ...}     (TradeLocker-style)
        t = c.get("time") or c.get("t")
        if t is None:
            parse_errors += 1
            continue

        if isinstance(t, str):
            dt = None
            # Strip day-of-week prefix: "Sat 2026.02.21 16:00" → "2026.02.21 16:00"
            t_clean = re.sub(r"^[A-Za-z]{3}\s+", "", t.strip())
            for fmt in ("%Y.%m.%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                        "%Y.%m.%d %H:%M:%S"):
                try:
                    dt = datetime.strptime(t_clean, fmt)
                    dt = dt.replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    continue
            if dt is None:
                parse_errors += 1
                continue
        elif isinstance(t, (int, float)):
            # If timestamp > 1e12, it's milliseconds
            ts = t / 1000 if t > 1e12 else t
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        else:
            parse_errors += 1
            continue

        dates.append(dt)
        opens.append(float(c.get("open") or c.get("o", 0)))
        highs.append(float(c.get("high") or c.get("h", 0)))
        lows.append(float(c.get("low") or c.get("l", 0)))
        closes.append(float(c.get("close") or c.get("c", 0)))
        volumes.append(float(c.get("volume") or c.get("tick_volume") or c.get("v", 0)))

    if not dates:
        _chart_log(f"PARSE FAILED: 0 valid dates from {len(candles)} candles, {parse_errors} parse errors")
        return jsonify({"error": "No valid candle data to chart"}), 404

    _chart_log(f"PARSED OK: {len(dates)} candles, {parse_errors} parse errors")
    _chart_log(f"PARSED date range: {dates[0]} → {dates[-1]}")

    df = pd.DataFrame({
        "Date": dates,
        "Open": opens,
        "High": highs,
        "Low": lows,
        "Close": closes,
        "Volume": volumes,
    })
    df.set_index("Date", inplace=True)
    df.index = pd.DatetimeIndex(df.index)

    # ── Calculate MAs ────────────────────────────────────────────────────
    for p in ma_periods:
        df[f"MA_{p}"] = df["Close"].rolling(window=p, min_periods=p).mean()

    # Trim extra lookback bars
    if requested_count is not None and max_ma > 0:
        trim = len(df) - requested_count
        if trim > 0:
            df = df.iloc[trim:]

    # ═════════════════════════════════════════════════════════════════════
    #  TradingView-style colour palette
    # ═════════════════════════════════════════════════════════════════════
    if theme == "light":
        bg_color = "#FFFFFF"
        face_color = "#FFFFFF"
        text_color = "#131722"
        grid_color = "#E0E3EB"
        border_color = "#E0E3EB"
        up_color = "#26A69A"
        down_color = "#EF5350"
        vol_up = "#26A69A"
        vol_down = "#EF5350"
        wick_up = "#26A69A"
        wick_down = "#EF5350"
    else:
        bg_color = "#131722"
        face_color = "#131722"
        text_color = "#D1D4DC"
        grid_color = "#1E222D"
        border_color = "#2A2E39"
        up_color = "#26A69A"
        down_color = "#EF5350"
        vol_up = "#26A69A"
        vol_down = "#EF5350"
        wick_up = "#26A69A"
        wick_down = "#EF5350"

    mc = mpf.make_marketcolors(
        up=up_color, down=down_color,
        edge={"up": up_color, "down": down_color},
        wick={"up": wick_up, "down": wick_down},
        volume={"up": vol_up, "down": vol_down},
        ohlc=up_color,
    )
    style = mpf.make_mpf_style(
        marketcolors=mc,
        facecolor=face_color,
        edgecolor=border_color,
        figcolor=bg_color,
        gridcolor=grid_color,
        gridstyle="-",
        gridaxis="both",
        y_on_right=True,
        rc={
            "font.size": 10,
            "axes.labelcolor": text_color,
            "xtick.color": text_color,
            "ytick.color": text_color,
        },
    )

    # ── Chart title ──────────────────────────────────────────────────────
    period_label = range_type if range_type else f"{len(df)} bars"
    title = f"{symbol}  ·  {timeframe}  ·  {period_label}"

    dpi = 100
    fig_w = width / dpi
    fig_h = height / dpi

    # ── Add-plots ────────────────────────────────────────────────────────
    addplots = []

    if show_volume:
        vol_colors = [vol_up if c >= o else vol_down for o, c in zip(df["Open"], df["Close"])]
        addplots.append(mpf.make_addplot(
            df["Volume"], panel=1, type="bar", color=vol_colors, ylabel="",
        ))

    ma_line_colors = ["#2962FF", "#FF6D00", "#AB47BC", "#00BCD4", "#FF5252", "#66BB6A"]
    for i, p in enumerate(ma_periods):
        col = f"MA_{p}"
        if col in df.columns:
            addplots.append(mpf.make_addplot(
                df[col], panel=0, type="line",
                color=ma_line_colors[i % len(ma_line_colors)], width=1.2,
            ))

    plot_kwargs = dict(
        type="candle", style=style, volume=False,
        title="", ylabel="", ylabel_lower="",
        figsize=(fig_w, fig_h), returnfig=True, tight_layout=False,
        scale_padding={"left": 0.08, "top": 0.6, "right": 1.0, "bottom": 0.5},
    )
    if addplots:
        plot_kwargs["addplot"] = addplots
        plot_kwargs["panel_ratios"] = (4, 1) if show_volume else (1,)
    elif show_volume:
        plot_kwargs["panel_ratios"] = (4, 1)

    fig, axes = mpf.plot(df, **plot_kwargs)

    # Title
    fig.text(0.04, 0.97, title, fontsize=13, fontweight="bold",
             color=text_color, va="top", ha="left")
    # Watermark
    fig.text(0.96, 0.97, "arrissadata.com", fontsize=9, fontweight="normal",
             color=text_color, alpha=0.45, va="top", ha="right")
    # MT5 badge
    fig.text(0.96, 0.94, "MT5", fontsize=8, fontweight="bold",
             color="#FF9800", alpha=0.6, va="top", ha="right")

    # MA legend
    if ma_periods:
        x_pos = 0.04
        for i, p in enumerate(ma_periods):
            color = ma_line_colors[i % len(ma_line_colors)]
            fig.text(x_pos, 0.94, f"MA({p})", fontsize=9, color=color,
                     va="top", ha="left")
            x_pos += 0.06

    # ── Axis styling ─────────────────────────────────────────────────────
    price_ax = axes[0]
    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_color(border_color)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color(border_color)
        for label in ax.get_xticklabels():
            label.set_rotation(0)
            label.set_ha("center")

    if show_volume:
        vol_ax = axes[2]
        fig.subplots_adjust(hspace=0.35)
        vol_bbox = vol_ax.get_position()
        price_bbox = price_ax.get_position()
        sep_y = (price_bbox.y0 + vol_bbox.y1) / 2
        sep_line = Line2D(
            [vol_bbox.x0, vol_bbox.x1], [sep_y, sep_y],
            transform=fig.transFigure, color=border_color,
            linewidth=1.0, clip_on=False,
        )
        fig.add_artist(sep_line)
        vol_ax.text(0.01, 0.92, "Vol", transform=vol_ax.transAxes,
                    fontsize=9, color=text_color, alpha=0.6, va="top", ha="left")

    # ── Current price dashed line ────────────────────────────────────────
    if not draw_position:
        last_close = df["Close"].iloc[-1]
        price_ax.axhline(y=last_close, color="#EF5350", linestyle="--",
                         linewidth=1.0, alpha=0.85, zorder=5)
        price_ax.text(
            1.002, last_close, f" {last_close:.5g}",
            transform=price_ax.get_yaxis_transform(),
            fontsize=8, color="#FFFFFF", fontweight="bold", va="center", ha="left",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#EF5350",
                      edgecolor="none", alpha=0.9),
        )

    # ── Quarters S&R ─────────────────────────────────────────────────────
    if quarters_snr:
        hh = df["High"].max()
        ll = df["Low"].min()
        q = (hh - ll) / 4
        snr_levels = [
            (ll - q,     "Ext Low",  "#2196F3"),
            (ll,         "Low",      "#2196F3"),
            (ll + q,     "25%",      "#2196F3"),
            (ll + 2*q,   "50%",      "#FF9800"),
            (ll + 3*q,   "75%",      "#EF5350"),
            (hh,         "High",     "#EF5350"),
            (hh + q,     "Ext High", "#EF5350"),
        ]
        for lp, label, color in snr_levels:
            price_ax.axhline(y=lp, color=color, linestyle="--",
                             linewidth=0.8, alpha=0.6, zorder=4)
            price_ax.text(
                -0.002, lp, f"{label} {lp:.5g} ",
                transform=price_ax.get_yaxis_transform(),
                fontsize=7, color=color, alpha=0.85, va="center", ha="right",
            )

    # ── Order Blocks ─────────────────────────────────────────────────────
    if order_blocks and quarters_snr:
        ob_hh = df["High"].max()
        ob_ll = df["Low"].min()
        ob_q = (ob_hh - ob_ll) / 4
        ob_q25 = ob_ll + ob_q
        ob_q75 = ob_ll + 3 * ob_q
        n = len(df)

        def _find_ob_idx(df, trigger_i, bearish):
            for j in range(trigger_i - 1, -1, -1):
                o, c = df["Open"].iloc[j], df["Close"].iloc[j]
                if bearish and c < o:
                    return j
                if not bearish and c > o:
                    return j
            return None

        ob_rects = []
        for i in range(n - 1, -1, -1):
            if df["Low"].iloc[i] <= ob_ll * 1.00001:
                ob_rects.append((i, min(df["Open"].iloc[i], df["Close"].iloc[i]),
                                 max(df["Open"].iloc[i], df["Close"].iloc[i]), "#2196F3"))
                break
        for i in range(n - 1, -1, -1):
            if df["Low"].iloc[i] <= ob_q25:
                idx = _find_ob_idx(df, i, bearish=True)
                if idx is not None:
                    ob_rects.append((idx, min(df["Open"].iloc[idx], df["Close"].iloc[idx]),
                                     max(df["Open"].iloc[idx], df["Close"].iloc[idx]), "#2196F3"))
                break
        for i in range(n - 1, -1, -1):
            if df["High"].iloc[i] >= ob_q75:
                idx = _find_ob_idx(df, i, bearish=False)
                if idx is not None:
                    ob_rects.append((idx, min(df["Open"].iloc[idx], df["Close"].iloc[idx]),
                                     max(df["Open"].iloc[idx], df["Close"].iloc[idx]), "#EF5350"))
                break
        for i in range(n - 1, -1, -1):
            if df["High"].iloc[i] >= ob_hh * 0.99999:
                ob_rects.append((i, min(df["Open"].iloc[i], df["Close"].iloc[i]),
                                 max(df["Open"].iloc[i], df["Close"].iloc[i]), "#EF5350"))
                break

        for bar_i, body_lo, body_hi, color in ob_rects:
            rw = n - bar_i + 2
            bh = body_hi - body_lo
            if bh < 1e-10:
                bh = ob_q * 0.05
            price_ax.add_patch(Rectangle(
                (bar_i - 0.5, body_lo), rw, bh,
                linewidth=0.8, edgecolor=color, facecolor=color,
                alpha=0.15, zorder=1,
            ))

    # ── Position Drawing ─────────────────────────────────────────────────
    if draw_position:
        n = len(df)
        if pos_entry_type == "market":
            _pos_idx = n - 1
            _pos_price = df["Close"].iloc[-1]
        else:
            _idx_arr = df.index.get_indexer([pos_entry_dt], method="nearest")
            _pos_idx = _idx_arr[0]
            _pos_price = df["Close"].iloc[_pos_idx]

        _avg = df["Close"].mean()
        if _avg >= 10000:
            _pt = 1.0
        elif _avg >= 1000:
            _pt = 0.1
        elif _avg >= 50:
            _pt = 0.01
        else:
            _pt = 0.0001

        if pos_sl_price is not None:
            _sl_p = pos_sl_price
        else:
            _sl_d = pos_sl_points * _pt
            _sl_p = _pos_price - _sl_d if pos_direction == "LONG" else _pos_price + _sl_d

        if pos_tp_price is not None:
            _tp_p = pos_tp_price
        else:
            _tp_d = pos_tp_points * _pt
            _tp_p = _pos_price + _tp_d if pos_direction == "LONG" else _pos_price - _tp_d

        _sl_pts = abs(_pos_price - _sl_p) / _pt
        _tp_pts = abs(_pos_price - _tp_p) / _pt

        _x0 = _pos_idx - 0.5
        _xlim_right = price_ax.get_xlim()[1]
        _x1 = max(n + 2, _xlim_right)
        _rw = _x1 - _x0

        # TP zone
        _tp_lo = min(_pos_price, _tp_p)
        _tp_hi = max(_pos_price, _tp_p)
        price_ax.add_patch(Rectangle(
            (_x0, _tp_lo), _rw, _tp_hi - _tp_lo,
            linewidth=0, facecolor="#26A69A", alpha=0.20, zorder=3,
        ))
        # SL zone
        _sl_lo = min(_pos_price, _sl_p)
        _sl_hi = max(_pos_price, _sl_p)
        price_ax.add_patch(Rectangle(
            (_x0, _sl_lo), _rw, _sl_hi - _sl_lo,
            linewidth=0, facecolor="#EF5350", alpha=0.20, zorder=3,
        ))

        price_ax.hlines(_pos_price, _x0, _x1, colors="#FFFFFF",
                        linewidths=1.2, linestyles="-", zorder=4)
        price_ax.hlines(_tp_p, _x0, _x1, colors="#26A69A",
                        linewidths=0.8, linestyles="--", zorder=4)
        price_ax.hlines(_sl_p, _x0, _x1, colors="#EF5350",
                        linewidths=0.8, linestyles="--", zorder=4)

        _rr = _tp_pts / _sl_pts if _sl_pts > 0 else 0

        price_ax.text(
            1.002, _pos_price, f" Entry {_pos_price:.5g}",
            transform=price_ax.get_yaxis_transform(),
            fontsize=7, color="#FFFFFF", fontweight="bold", va="center", ha="left",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#555555",
                      edgecolor="none", alpha=0.9),
        )
        price_ax.text(
            1.002, _tp_p, f" TP {_tp_p:.5g}  +{_tp_pts:.0f}pts",
            transform=price_ax.get_yaxis_transform(),
            fontsize=7, color="#FFFFFF", fontweight="bold", va="center", ha="left",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#26A69A",
                      edgecolor="none", alpha=0.9),
        )
        price_ax.text(
            1.002, _sl_p, f" SL {_sl_p:.5g}  -{_sl_pts:.0f}pts",
            transform=price_ax.get_yaxis_transform(),
            fontsize=7, color="#FFFFFF", fontweight="bold", va="center", ha="left",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#EF5350",
                      edgecolor="none", alpha=0.9),
        )

        _pos_label = "BUY" if pos_direction == "LONG" else "SELL"
        _pos_label_color = "#26A69A" if pos_direction == "LONG" else "#EF5350"
        fig.text(0.04, 0.93, f"{_pos_label}   R:R  1:{_rr:.1f}",
                 fontsize=11, fontweight="bold", color=_pos_label_color,
                 va="top", ha="left")

        _cur_lo, _cur_hi = price_ax.get_ylim()
        _margin = max(_tp_hi - _sl_lo, 0) * 0.08
        _new_lo = min(_cur_lo, _sl_lo - _margin)
        _new_hi = max(_cur_hi, _tp_hi + _margin)
        if _new_lo < _cur_lo or _new_hi > _cur_hi:
            price_ax.set_ylim(_new_lo, _new_hi)

    # ═════════════════════════════════════════════════════════════════════
    #  Render PNG
    # ═════════════════════════════════════════════════════════════════════
    _chart_log(f"RENDERING: {width}x{height} theme={theme} volume={show_volume}")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight",
                facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close(fig)
    buf.seek(0)
    png_size = buf.getbuffer().nbytes
    _chart_log(f"RENDER DONE: PNG size={png_size} bytes")
    _chart_log(f"SENDING image/png response for {symbol}_{timeframe}_mt5.png")
    _chart_log("=" * 70)

    return send_file(buf, mimetype="image/png",
                     download_name=f"{symbol}_{timeframe}_mt5.png")
