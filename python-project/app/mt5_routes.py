# ── Arrissa Data · Copyright (c) 2026 Arrissa Pty Ltd ──
# https://arrissadata.com · https://arrissa.trade · @davidrichchild
# See LICENSE for attribution requirements.

"""
MT5 Market Data API — File-Queue Bridge (Python/Flask port of mt5-market-data-api.php)

The MT5 EA polls  GET  /api/mt5/             → receives next pending .req.json
The MT5 EA posts  POST /api/mt5/             → writes .res.json with candle data
Clients call      GET  /api/mt5/?api_key=…&symbol=…&rangeType=…  → enqueue, wait, return

Version: 1.4 (Python port)
"""

import glob
import json
import os
import re
import time
import uuid
import logging
from datetime import datetime

from flask import Blueprint, request, jsonify

from app.config import API_KEY
from app.database import SessionLocal
from app.models.user import User

logger = logging.getLogger(__name__)

# Toggle debug logging (mirrors $debugEnabled)
DEBUG_ENABLED = os.getenv("MT5_DEBUG", "false").lower() == "true"

mt5_bp = Blueprint("mt5", __name__, url_prefix="/api/mt5")

# ── Directories ──────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_DIR = os.path.join(BASE_DIR, "mt5_queue")
DEBUG_FILE = os.path.join(BASE_DIR, "mt5-debug.log")

os.makedirs(QUEUE_DIR, exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════

def debug_log(message: str):
    """Append to debug log with timestamp (mirrors PHP debug_log)."""
    if not DEBUG_ENABLED:
        return
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(DEBUG_FILE, "a") as f:
            f.write(f"[{ts}] {message}\n")
    except OSError:
        pass


# ── Volume parameter detection ───────────────────────────────────────────
def detect_volume_parameter(params: dict) -> dict:
    volume_params = ["candle-volume", "candlevolume", "volume"]
    for p in volume_params:
        if p in params:
            val = params[p]
            enabled = val in ("true", "1")
            debug_log(f"Volume parameter detected: {p} = {val} (enabled: {enabled})")
            return {"detected": True, "parameter": p, "enabled": enabled}
    return {"detected": False, "parameter": None, "enabled": False}


# ── Indicator validation ─────────────────────────────────────────────────
VALID_INDICATORS = [
    "rsi", "bb", "bands", "macd", "stoch", "stochastic", "atr", "sar",
    "ichimoku", "momentum", "envelopes", "cci", "demarker", "wpr",
    "stddev", "alligator", "fractals", "ac", "ao", "obv", "mfi",
]

MA_PATTERN = re.compile(r"^(ma|ema|sma|smma|lwma)_\d+$")

SKIP_PARAMS = {
    "api_key", "symbol", "timeframe", "rangeType", "count",
    "pretend_date", "pretend_time", "data", "dataField",
    "candle-volume", "candlevolume", "volume",
}


def validate_direct_indicators(params: dict) -> dict:
    errors = []
    count = 0
    for key, value in params.items():
        if key in SKIP_PARAMS:
            continue
        # MA patterns
        if MA_PATTERN.match(key):
            count += 1
            if value and not re.match(r"^[a-z,\d.]+$", value, re.I):
                errors.append(f"Invalid parameters for '{key}': '{value}'. Use format like 'e,20' or '20'")
            continue
        base = re.sub(r"\d+$", "", key)
        if base in VALID_INDICATORS or key in VALID_INDICATORS:
            count += 1
            if value and not re.match(r"^[\d.,]+$", value):
                errors.append(f"Invalid parameters for '{key}': '{value}'. Use comma-separated numbers")
    if count > 30:
        errors.append(f"Too many indicators requested ({count}). Maximum 30 indicators per request.")
    return {"valid": len(errors) == 0, "errors": errors, "indicator_count": count}


# ── last-x-minutes validation ────────────────────────────────────────────
def validate_last_minutes_format(range_type: str) -> dict:
    m = re.match(r"^last-(\d+)-minutes$", range_type)
    if m:
        minutes = int(m.group(1))
        if 1 <= minutes <= 1440:
            return {"valid": True, "minutes": minutes, "type": "last-x-minutes"}
        return {"valid": False, "error": f"Minutes value must be between 1 and 1440 (24 hours). Got: {minutes}"}
    return {"valid": True, "type": "standard"}


# ── Range type validation ────────────────────────────────────────────────
VALID_RANGE_TYPES = [
    "last-five-minutes", "last-hour", "last-6-hours", "last-12-hours",
    "last-48-hours", "last-3-days", "last-4-days", "last-5-days",
    "last-7-days", "last-14-days", "last-30-days",
    "today", "yesterday", "this-week", "last-week",
    "this-month", "last-month", "last-3-months", "last-6-months",
    "this-year", "last-12-months",
    "future",
]


def validate_range_type(range_type: str) -> dict:
    if not range_type:
        return {"valid": False, "error": "rangeType cannot be empty"}
    minutes_check = validate_last_minutes_format(range_type)
    if not minutes_check["valid"]:
        return minutes_check
    if minutes_check["type"] == "last-x-minutes":
        debug_log(f"Validated last-x-minutes format: {range_type} = {minutes_check['minutes']} minutes")
        return minutes_check
    if range_type in VALID_RANGE_TYPES:
        return {"valid": True, "type": "standard"}
    return {
        "valid": False,
        "error": (
            f"Invalid rangeType '{range_type}'. Supported: "
            + ", ".join(VALID_RANGE_TYPES)
            + ", or last-X-minutes format (where X is 1-1440)"
        ),
    }


# ── Timeframe validation ─────────────────────────────────────────────────
VALID_TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"]


def validate_timeframe(tf: str) -> dict:
    if not tf:
        return {"valid": True}
    if tf in VALID_TIMEFRAMES:
        return {"valid": True}
    return {"valid": False, "error": f"Invalid timeframe '{tf}'. Supported: {', '.join(VALID_TIMEFRAMES)}"}


# ── Symbol validation ────────────────────────────────────────────────────
def validate_symbol(symbol: str) -> dict:
    if not symbol:
        return {"valid": False, "error": "Symbol is required"}
    if not re.match(r"^[A-Za-z0-9._-]+$", symbol):
        return {"valid": False, "error": "Invalid symbol format"}
    if len(symbol) > 20:
        return {"valid": False, "error": "Symbol too long (max 20 characters)"}
    return {"valid": True}


# ── Count validation ─────────────────────────────────────────────────────
def validate_count(count) -> dict:
    if count is None:
        return {"valid": True}
    try:
        c = int(count)
    except (ValueError, TypeError):
        return {"valid": False, "error": f"Count must be a number. Got: {count}"}
    if c < 1 or c > 5000:
        return {"valid": False, "error": f"Count must be between 1 and 5000. Got: {c}"}
    return {"valid": True, "count": c}


# ── Pretend date / time validation ────────────────────────────────────────
def validate_pretend_date(date: str) -> dict:
    if not date:
        return {"valid": True}
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        return {"valid": False, "error": "Invalid pretend_date format. Use YYYY-MM-DD"}
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return {"valid": False, "error": "Invalid pretend_date value"}
    return {"valid": True}


def validate_pretend_time(t: str) -> dict:
    if not t:
        return {"valid": True}
    if not re.match(r"^\d{2}:\d{2}$", t):
        return {"valid": False, "error": "Invalid pretend_time format. Use HH:MM"}
    parts = t.split(":")
    h, m = int(parts[0]), int(parts[1])
    if h < 0 or h > 23 or m < 0 or m > 59:
        return {"valid": False, "error": "Invalid pretend_time value"}
    return {"valid": True}


# ── dataField validation ─────────────────────────────────────────────────
VALID_DATA_FIELDS = ["open", "high", "low", "close", "volume"]


def validate_data_field(df: str) -> dict:
    if not df:
        return {"valid": True}
    if df in VALID_DATA_FIELDS:
        return {"valid": True}
    return {"valid": False, "error": f"Invalid dataField '{df}'. Supported: {', '.join(VALID_DATA_FIELDS)}"}


# ── Volume parameter validation ──────────────────────────────────────────
def validate_volume_parameter(params: dict) -> dict:
    vol = detect_volume_parameter(params)
    if vol["detected"]:
        val = params[vol["parameter"]]
        if val not in ("true", "false", "1", "0"):
            return {"valid": False, "error": f"Invalid value for '{vol['parameter']}': '{val}'. Use 'true' or 'false'"}
        debug_log(f"Volume parameter validated: {vol['parameter']} = {val}")
    return {"valid": True}


# ── Comprehensive parameter validation ───────────────────────────────────
def validate_request_parameters(params: dict) -> list:
    errors = []

    if "symbol" in params:
        c = validate_symbol(params["symbol"])
        if not c["valid"]:
            errors.append(c["error"])
    if "rangeType" in params:
        c = validate_range_type(params["rangeType"])
        if not c["valid"]:
            errors.append(c["error"])
    if "timeframe" in params:
        c = validate_timeframe(params["timeframe"])
        if not c["valid"]:
            errors.append(c["error"])
    if "count" in params:
        c = validate_count(params["count"])
        if not c["valid"]:
            errors.append(c["error"])
    if "pretend_date" in params:
        c = validate_pretend_date(params["pretend_date"])
        if not c["valid"]:
            errors.append(c["error"])
    if "pretend_time" in params:
        c = validate_pretend_time(params["pretend_time"])
        if not c["valid"]:
            errors.append(c["error"])
    if "dataField" in params:
        c = validate_data_field(params["dataField"])
        if not c["valid"]:
            errors.append(c["error"])
    if "data" in params:
        c = validate_data_field(params["data"])
        if not c["valid"]:
            errors.append(c["error"])

    vol = validate_volume_parameter(params)
    if not vol["valid"]:
        errors.append(vol["error"])

    ind = validate_direct_indicators(params)
    if not ind["valid"]:
        errors.extend(ind["errors"])

    # pretend_date & pretend_time must be used together
    if params.get("pretend_date") and not params.get("pretend_time"):
        errors.append("pretend_time is required when pretend_date is specified")
    if params.get("pretend_time") and not params.get("pretend_date"):
        errors.append("pretend_date is required when pretend_time is specified")

    return errors


# ── Authentication helper (mirrors PHP authenticate()) ────────────────────
def authenticate_request(params: dict):
    """
    Returns None on success, or a (response_body, status_code) tuple on failure.
    Accepts api_key from query string (matching the PHP behaviour).
    """
    api_key = params.get("api_key")
    if not api_key:
        return jsonify({"vestor_data": {"error": "Missing API key"}}), 401

    # Check against master key first
    if api_key == API_KEY:
        return None

    # Check user keys
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.api_key == api_key).first()
        if not user:
            return jsonify({"vestor_data": {"error": "Invalid API key"}}), 401
    finally:
        db.close()
    return None


# ── Extract indicator params from query string ───────────────────────────
def extract_indicator_params(params: dict) -> dict:
    volume_params = {"candle-volume", "candlevolume", "volume"}
    indicators = {}
    for key, value in params.items():
        if key in SKIP_PARAMS:
            continue
        if key in volume_params:
            continue
        if MA_PATTERN.match(key):
            indicators[key] = value
            debug_log(f"Found MA indicator parameter: {key} = {value}")
            continue
        base = re.sub(r"\d+$", "", key)
        if base in VALID_INDICATORS or key in VALID_INDICATORS:
            indicators[key] = value
            debug_log(f"Found indicator parameter: {key} = {value}")
    return indicators


# ═══════════════════════════════════════════════════════════════════════════
#  Garbage-collect stale queue files (called on every request, like the PHP)
# ═══════════════════════════════════════════════════════════════════════════

def _gc_queue():
    """Remove .req.json and .res.json files older than 60 seconds."""
    now = time.time()
    for pattern in ("*.req.json", "*.res.json"):
        for fpath in glob.glob(os.path.join(QUEUE_DIR, pattern)):
            try:
                if os.path.isfile(fpath) and os.path.getmtime(fpath) < now - 60:
                    os.unlink(fpath)
                    # Also remove the sibling
                    sibling = fpath.replace(".req.json", ".res.json") if fpath.endswith(".req.json") else fpath.replace(".res.json", ".req.json")
                    if os.path.isfile(sibling):
                        os.unlink(sibling)
            except OSError:
                pass


# ═══════════════════════════════════════════════════════════════════════════
#  Before every request: run GC (mirrors PHP top-level glob cleanup)
# ═══════════════════════════════════════════════════════════════════════════

@mt5_bp.before_request
def before_mt5_request():
    _gc_queue()


# ═══════════════════════════════════════════════════════════════════════════
#  POST /api/mt5/   — EA submits candle data (writes .res.json)
# ═══════════════════════════════════════════════════════════════════════════

@mt5_bp.route("/market-data-api", methods=["POST"], strict_slashes=False)
def mt5_ea_post():
    """
    EA POST: receive candle data & write response file.
    Expects form-encoded: request_id, symbol, candles (JSON string), currentPrice
    """
    request_id = request.form.get("request_id", "")
    symbol = request.form.get("symbol", "")
    candles_raw = request.form.get("candles", "")
    current_price = request.form.get("currentPrice")

    if not request_id or not candles_raw:
        debug_log(f"EA POST missing request_id or candles: request_id='{request_id}'")
        return jsonify({"vestor_data": {"error": "Missing request_id or candles"}}), 400

    try:
        candles = json.loads(candles_raw)
    except (json.JSONDecodeError, TypeError):
        debug_log("EA POST invalid candles JSON")
        return jsonify({"vestor_data": {"error": "Invalid candles JSON"}}), 400

    if not isinstance(candles, list):
        debug_log("EA POST candles is not an array")
        return jsonify({"vestor_data": {"error": "Invalid candles JSON"}}), 400

    # Build response data (internal format — no vestor_data wrapper)
    response_data = {
        "request_id": request_id,
        "symbol": symbol,
        "candles": candles,
    }
    if current_price is not None:
        try:
            response_data["currentPrice"] = float(current_price)
        except (ValueError, TypeError):
            pass

    # Include additional metadata fields from EA
    additional_fields = [
        "rangeType", "timeframe", "dataField", "pretend_date", "pretend_time",
        "count", "ignoreSunday", "dayOfWeek", "candleVolume", "isCrypto",
        "partialCandle",
    ]
    for field in additional_fields:
        val = request.form.get(field)
        if val is not None:
            response_data[field] = val

    # Special handling for last-x-minutes format
    rt = request.form.get("rangeType")
    if rt:
        minutes_check = validate_last_minutes_format(rt)
        if minutes_check["valid"] and minutes_check["type"] == "last-x-minutes":
            response_data["minutes_requested"] = minutes_check["minutes"]
            response_data["range_format"] = "last-x-minutes"
            debug_log(f"EA POST processed last-x-minutes: {rt} = {minutes_check['minutes']} minutes")

    # Write response file
    res_file = os.path.join(QUEUE_DIR, f"{request_id}.res.json")
    with open(res_file, "w") as f:
        json.dump(response_data, f)

    debug_log(f"EA POST wrote response for request_id={request_id} with {len(candles)} candles")

    return jsonify({"vestor_data": {"status": "ok", "candles_received": len(candles)}})


# ═══════════════════════════════════════════════════════════════════════════
#  GET /api/mt5/   — Client request OR EA polling
# ═══════════════════════════════════════════════════════════════════════════

@mt5_bp.route("/market-data-api", methods=["GET"], strict_slashes=False)
def mt5_get():
    params = dict(request.args)
    symbol = params.get("symbol")
    range_type = params.get("rangeType")
    timeframe = params.get("timeframe")
    count = params.get("count")
    pretend_d = params.get("pretend_date")
    pretend_t = params.get("pretend_time")
    data_field = params.get("dataField") or params.get("data")

    # ── 2) Expanded mode: symbol + rangeType ─────────────────────────────
    if symbol and range_type:
        auth_err = authenticate_request(params)
        if auth_err:
            return auth_err

        validation_errors = validate_request_parameters(params)
        if validation_errors:
            debug_log(f"Client GET validation errors: {', '.join(validation_errors)}")
            return jsonify({
                "vestor_data": {
                    "error": "Validation failed",
                    "details": validation_errors,
                }
            }), 400

        minutes_info = validate_last_minutes_format(range_type)
        if minutes_info["valid"] and minutes_info["type"] == "last-x-minutes":
            debug_log(f"Client GET processing last-x-minutes: {range_type} = {minutes_info['minutes']} minutes")

        volume_info = detect_volume_parameter(params)
        if volume_info["detected"]:
            debug_log(f"Client GET detected volume parameter: {volume_info['parameter']} = {volume_info['enabled']}")

        indicator_params = extract_indicator_params(params)

        request_id = f"req_{uuid.uuid4().hex}"
        req_file = os.path.join(QUEUE_DIR, f"{request_id}.req.json")
        res_file = os.path.join(QUEUE_DIR, f"{request_id}.res.json")

        request_data = {
            "request_id": request_id,
            "symbol": symbol,
            "rangeType": range_type,
        }
        if pretend_d:
            request_data["pretend_date"] = pretend_d
        if pretend_t:
            request_data["pretend_time"] = pretend_t
        if data_field:
            request_data["dataField"] = data_field
        if timeframe:
            request_data["timeframe"] = timeframe
        if count:
            request_data["count"] = int(count)

        # Add volume parameter
        if volume_info["detected"]:
            request_data[volume_info["parameter"]] = "true" if volume_info["enabled"] else "false"

        # Add indicator parameters
        for k, v in indicator_params.items():
            request_data[k] = v

        # Add metadata for last-x-minutes
        if minutes_info["valid"] and minutes_info["type"] == "last-x-minutes":
            request_data["minutes_requested"] = minutes_info["minutes"]
            request_data["range_format"] = "last-x-minutes"

        # Write request file (no vestor_data wrapper — internal communication)
        with open(req_file, "w") as f:
            json.dump(request_data, f)

        ind_str = f" with indicators: {','.join(indicator_params.keys())}" if indicator_params else ""
        vol_str = f" with volume: {volume_info['parameter']}={volume_info['enabled']}" if volume_info["detected"] else ""
        debug_log(f"Client GET enqueued expanded request_id={request_id} for {symbol} {range_type}{ind_str}{vol_str}")

        # Poll for response (timeout 240 s, check every 200 ms)
        return _wait_for_response(
            request_id, res_file, symbol, range_type, timeframe, count,
            indicator_params, volume_info, minutes_info, mode="expanded",
        )

    # ── 2b) Legacy mode: symbol + timeframe + count ──────────────────────
    elif symbol and timeframe and count:
        auth_err = authenticate_request(params)
        if auth_err:
            return auth_err

        legacy_params = {
            "symbol": symbol,
            "timeframe": timeframe,
            "count": count,
        }
        if pretend_d:
            legacy_params["pretend_date"] = pretend_d
        if pretend_t:
            legacy_params["pretend_time"] = pretend_t
        if data_field:
            legacy_params["dataField"] = data_field

        volume_info = detect_volume_parameter(params)
        if volume_info["detected"]:
            legacy_params[volume_info["parameter"]] = "true" if volume_info["enabled"] else "false"

        indicator_params = extract_indicator_params(params)
        for k, v in indicator_params.items():
            legacy_params[k] = v

        validation_errors = validate_request_parameters(legacy_params)
        if validation_errors:
            debug_log(f"Client GET legacy validation errors: {', '.join(validation_errors)}")
            return jsonify({
                "vestor_data": {
                    "error": "Validation failed",
                    "details": validation_errors,
                }
            }), 400

        request_id = f"req_{uuid.uuid4().hex}"
        req_file = os.path.join(QUEUE_DIR, f"{request_id}.req.json")
        res_file = os.path.join(QUEUE_DIR, f"{request_id}.res.json")

        request_data = {
            "request_id": request_id,
            "symbol": symbol,
            "timeframe": timeframe,
            "count": int(count),
        }
        if pretend_d:
            request_data["pretend_date"] = pretend_d
        if pretend_t:
            request_data["pretend_time"] = pretend_t
        if data_field:
            request_data["dataField"] = data_field
        if volume_info["detected"]:
            request_data[volume_info["parameter"]] = "true" if volume_info["enabled"] else "false"
        for k, v in indicator_params.items():
            request_data[k] = v

        with open(req_file, "w") as f:
            json.dump(request_data, f)

        ind_str = f" with indicators: {','.join(indicator_params.keys())}" if indicator_params else ""
        vol_str = f" with volume: {volume_info['parameter']}={volume_info['enabled']}" if volume_info["detected"] else ""
        debug_log(f"Client GET enqueued legacy request_id={request_id} for {symbol} {timeframe} count={count}{ind_str}{vol_str}")

        minutes_info = {"valid": False, "type": "standard"}
        return _wait_for_response(
            request_id, res_file, symbol, None, timeframe, count,
            indicator_params, volume_info, minutes_info, mode="legacy",
        )

    # ── 2c) Invalid params (some non-api_key params present) ─────────────
    elif params and "api_key" not in params:
        return jsonify({
            "vestor_data": {
                "error": "Invalid request parameters",
                "usage": {
                    "expanded_mode": "GET ?api_key=xxx&symbol=EURUSD&rangeType=last-hour&timeframe=M5&ema_1=e,20&ema_2=50&rsi=14&candle-volume=true",
                    "legacy_mode": "GET ?api_key=xxx&symbol=EURUSD&timeframe=M5&count=100&ma_1=s,50&ma_2=e,20&atr=14&volume=true",
                    "last_x_minutes": "GET ?api_key=xxx&symbol=EURUSD&rangeType=last-15-minutes&timeframe=M1&rsi=9&candlevolume=true",
                    "data_field_only": "GET ?api_key=xxx&symbol=EURUSD&rangeType=last-hour&timeframe=M1&dataField=volume",
                    "supported_ranges": "last-X-minutes (where X is 1-1440), last-hour, today, yesterday, this-week, etc.",
                    "supported_timeframes": "M1, M5, M15, M30, H1, H4, D1, W1, MN1",
                    "data_fields": "open, high, low, close, volume (tick volume)",
                    "volume_parameters": {
                        "candle-volume": "&candle-volume=true (include tick volume in each candle)",
                        "candlevolume": "&candlevolume=true (alternative without hyphen)",
                        "volume": "&volume=true (short form)",
                        "note": "Any of these three parameters will enable tick volume in candle output",
                    },
                    "volume_examples": {
                        "with_volume": "?api_key=xxx&symbol=EURUSD&timeframe=H1&count=100&candle-volume=true",
                        "without_volume": "?api_key=xxx&symbol=EURUSD&timeframe=H1&count=100",
                        "volume_only": "?api_key=xxx&symbol=EURUSD&timeframe=H1&count=100&dataField=volume",
                    },
                    "multiple_ma_indicators": {
                        "format": "ma_1=type,period or ma_1=period (defaults to SMA)",
                        "types": "e=EMA, s=SMA, sm=SMMA, l=LWMA",
                        "examples": {
                            "ma_1=e,20": "EMA with period 20",
                            "ma_2=50": "SMA with period 50 (default)",
                            "ema_1=20&ema_2=50": "Two EMAs with periods 20 and 50",
                            "sma_1=s,20&ema_1=e,50": "SMA 20 and EMA 50",
                        },
                    },
                    "direct_indicators": {
                        "moving_averages": "&ma_1=period, &ema_1=period, &sma_1=period, &smma_1=period, &lwma_1=period",
                        "oscillators": "&rsi=period, &stoch=k,d,slowing, &cci=period, &wpr=period, &mfi=period",
                        "trend_indicators": "&macd=fast,slow,signal, &sar=step,maximum, &ichimoku=tenkan,kijun,senkou",
                        "volatility": "&bb=period,shift,deviation, &atr=period, &envelopes=period,deviation",
                        "volume_indicators": "&obv=volume_type (0=tick, 1=real)",
                        "bill_williams": "&ac, &ao, &alligator=jaw,teeth,lips, &fractals",
                        "other": "&momentum=period, &demarker=period, &stddev=period",
                    },
                },
            }
        }), 400

    # ── 3) EA polling (no query params) → return next pending request ─────
    if not params:
        pending = sorted(glob.glob(os.path.join(QUEUE_DIR, "*.req.json")))
        if pending:
            fpath = pending[0]
            try:
                with open(fpath, "r") as f:
                    raw = f.read()
                debug_log(f"EA polling, returning pending request: {raw}")
                os.unlink(fpath)  # hand it out only once
                return raw, 200, {"Content-Type": "application/json"}
            except OSError:
                pass

    # ── 4) No pending request & no query params → API docs ───────────────
    debug_log("No pending request and no query params - returning API documentation")
    return jsonify({
        "vestor_data": {
            "message": "Market Data API v1.4 - Enhanced Volume Parameter Support",
            "status": "active",
            "documentation": {
                "expanded_mode": {
                    "url": "?api_key=YOUR_KEY&symbol=SYMBOL&rangeType=RANGE&timeframe=TF&INDICATORS&VOLUME",
                    "example": "?api_key=abc123&symbol=EURUSD&rangeType=last-30-minutes&timeframe=M1&rsi=14&ema_1=e,20&ema_2=50&atr=14&candle-volume=true",
                    "data_field_example": "?api_key=abc123&symbol=EURUSD&rangeType=last-hour&timeframe=M1&dataField=volume",
                    "supported_ranges": {
                        "dynamic": "last-X-minutes (where X is 1-1440, e.g., last-5-minutes, last-30-minutes)",
                        "fixed": "last-hour, today, yesterday, this-week, last-week, this-month, etc.",
                    },
                },
                "legacy_mode": {
                    "url": "?api_key=YOUR_KEY&symbol=SYMBOL&timeframe=TF&count=NUMBER&INDICATORS&VOLUME",
                    "example": "?api_key=abc123&symbol=EURUSD&timeframe=M5&count=100&ma_1=s,50&ema_1=e,20&bb=20,0,2.0&volume=true",
                    "data_field_example": "?api_key=abc123&symbol=EURUSD&timeframe=M5&count=100&dataField=close",
                },
                "volume_parameter_support": {
                    "description": "Multiple parameter names supported for volume control",
                    "parameters": {
                        "candle-volume": "Primary parameter name (with hyphen)",
                        "candlevolume": "Alternative without hyphen",
                        "volume": "Short form parameter",
                    },
                    "values": {
                        "true": "Enable tick volume in each candle",
                        "false": "Disable tick volume (default)",
                        "1": "Enable tick volume (alternative)",
                        "0": "Disable tick volume (alternative)",
                    },
                    "examples": {
                        "enable_volume_1": "&candle-volume=true",
                        "enable_volume_2": "&candlevolume=true",
                        "enable_volume_3": "&volume=true",
                        "disable_volume_1": "&candle-volume=false",
                        "disable_volume_2": "omit parameter (default)",
                        "volume_only_data": "&dataField=volume (returns only volume array)",
                    },
                },
                "optional_parameters": {
                    "pretend_date": "YYYY-MM-DD format for backtesting",
                    "pretend_time": "HH:MM format (required with pretend_date)",
                    "dataField": "open|high|low|close|volume (return single field only as array)",
                    "volume_control": "candle-volume=true|false (include tick volume in each candle when dataField not used)",
                },
                "data_field_functionality": {
                    "description": "When dataField is specified, returns ONLY that field as an array of values",
                    "volume_note": "dataField=volume returns tick volume values",
                    "examples": {
                        "dataField=open": "Returns [1.2345, 1.2346, 1.2347, ...]",
                        "dataField=close": "Returns [1.2350, 1.2355, 1.2360, ...]",
                        "dataField=volume": "Returns [123, 456, 789, ...] (tick volume)",
                        "no_dataField_with_volume": "Returns full OHLC candle objects with volume field when volume parameter is true",
                        "no_dataField_without_volume": "Returns full OHLC candle objects without volume field (default)",
                    },
                },
                "enhanced_ma_support": {
                    "format": "ma_X=type,period or ma_X=period (where X is 1-10)",
                    "types": {
                        "e": "EMA (Exponential Moving Average)",
                        "s": "SMA (Simple Moving Average) - default",
                        "sm": "SMMA (Smoothed Moving Average)",
                        "l": "LWMA (Linear Weighted Moving Average)",
                    },
                    "examples": {
                        "ma_1=e,20&ma_2=50": "EMA 20 and SMA 50",
                        "ema_1=20&ema_2=50": "Two EMAs with periods 20 and 50",
                        "sma_1=20&lwma_1=l,50": "SMA 20 and LWMA 50",
                    },
                },
                "direct_indicator_parameters": {
                    "format": "Add indicators directly as URL parameters: &rsi=14&ema_1=e,20&atr=14",
                    "moving_averages": {
                        "ma_X": "&ma_1=period or &ma_1=type,period (Multiple MAs supported)",
                        "ema_X": "&ema_1=period (Multiple EMAs supported)",
                        "sma_X": "&sma_1=period (Multiple SMAs supported)",
                        "smma_X": "&smma_1=period (Multiple SMMAs supported)",
                        "lwma_X": "&lwma_1=period (Multiple LWMAs supported)",
                    },
                    "oscillators": {
                        "rsi": "&rsi=period (e.g., &rsi=14)",
                        "stoch": "&stoch=k_period,d_period,slowing (e.g., &stoch=5,3,3)",
                        "cci": "&cci=period (e.g., &cci=14)",
                        "wpr": "&wpr=period (e.g., &wpr=14)",
                        "mfi": "&mfi=period (e.g., &mfi=14)",
                        "momentum": "&momentum=period (e.g., &momentum=14)",
                    },
                    "trend_indicators": {
                        "macd": "&macd=fast,slow,signal (e.g., &macd=12,26,9)",
                        "sar": "&sar=step,maximum (e.g., &sar=0.02,0.2)",
                        "ichimoku": "&ichimoku=tenkan,kijun,senkou (e.g., &ichimoku=9,26,52)",
                    },
                    "volatility_indicators": {
                        "bb": "&bb=period,shift,deviation (e.g., &bb=20,0,2.0)",
                        "atr": "&atr=period (e.g., &atr=14)",
                        "envelopes": "&envelopes=period,deviation (e.g., &envelopes=14,0.1)",
                        "stddev": "&stddev=period (e.g., &stddev=20)",
                    },
                    "volume_indicators": {
                        "obv": "&obv=volume_type (e.g., &obv=0 for tick, &obv=1 for real)",
                    },
                    "bill_williams": {
                        "ac": "&ac (no parameters)",
                        "ao": "&ao (no parameters)",
                        "alligator": "&alligator=jaw,teeth,lips (e.g., &alligator=13,8,5)",
                        "fractals": "&fractals (no parameters)",
                    },
                    "other_indicators": {
                        "demarker": "&demarker=period (e.g., &demarker=14)",
                    },
                },
                "complete_examples": {
                    "basic_with_volume": "?api_key=abc123&symbol=EURUSD&timeframe=H1&count=100&candle-volume=true",
                    "basic_without_volume": "?api_key=abc123&symbol=EURUSD&timeframe=H1&count=100",
                    "volume_data_only": "?api_key=abc123&symbol=EURUSD&timeframe=H1&count=100&dataField=volume",
                    "complex_with_indicators_and_volume": "?api_key=abc123&symbol=EURUSD&rangeType=last-hour&timeframe=M5&rsi=14&ema_1=e,20&bb=20,0,2.0&candlevolume=true",
                    "trading_strategy_setup": "?api_key=abc123&symbol=EURUSD&rangeType=today&timeframe=M15&ema_1=e,20&ema_2=e,50&macd=12,26,9&rsi=14&atr=14&volume=true",
                },
                "new_features_v1_4": {
                    "multiple_volume_parameters": "Support for candle-volume, candlevolume, and volume parameters",
                    "enhanced_volume_validation": "Proper validation and error handling for volume parameters",
                    "volume_parameter_detection": "Automatic detection and forwarding of volume parameters to EA",
                    "improved_logging": "Enhanced debug logging for volume parameter processing",
                    "backward_compatibility": "Full backward compatibility with existing volume functionality",
                },
            },
        }
    })


# ═══════════════════════════════════════════════════════════════════════════
#  Poll for EA response (shared between expanded + legacy modes)
# ═══════════════════════════════════════════════════════════════════════════

def _wait_for_response(
    request_id, res_file, symbol, range_type, timeframe, count,
    indicator_params, volume_info, minutes_info, mode="expanded",
):
    """Block up to 240 s, polling every 200 ms for the .res.json file."""
    start = time.time()
    timeout = 240

    while time.time() - start < timeout:
        if os.path.isfile(res_file):
            try:
                with open(res_file, "r") as f:
                    response = json.load(f)
            except (json.JSONDecodeError, OSError):
                time.sleep(0.2)
                continue

            if response.get("request_id") == request_id:
                try:
                    os.unlink(res_file)
                except OSError:
                    pass

                candle_count = len(response.get("candles", []))
                debug_log(f"Client GET returning {mode} data for request_id={request_id} with {candle_count} candles")

                # Add request metadata
                metadata = {
                    "symbol": symbol,
                    "requested_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "processing_time_ms": int((time.time() - start) * 1000),
                }
                if mode == "legacy":
                    metadata["timeframe"] = timeframe
                    metadata["count"] = int(count) if count else None
                    metadata["mode"] = "legacy"
                else:
                    metadata["rangeType"] = range_type
                    if timeframe:
                        metadata["timeframe"] = timeframe

                if indicator_params:
                    metadata["indicators_requested"] = list(indicator_params.keys())
                if volume_info["detected"]:
                    metadata["volume_parameter"] = volume_info["parameter"]
                    metadata["volume_enabled"] = volume_info["enabled"]
                if minutes_info.get("valid") and minutes_info.get("type") == "last-x-minutes":
                    metadata["minutes_requested"] = minutes_info["minutes"]
                    metadata["range_format"] = "last-x-minutes"

                response["request_metadata"] = metadata

                return jsonify({"vestor_data": response})

        time.sleep(0.2)

    debug_log(f"Client GET timeout waiting for EA for request_id={request_id}")
    return jsonify({"vestor_data": {"error": "Timeout waiting for Data Server"}}), 504
