# ── Arrissa Data · Copyright (c) 2026 Arrissa Pty Ltd ──
# https://arrissadata.com · https://arrissa.trade · @davidrichchild
# See LICENSE for attribution requirements.

"""
MT5 Order / Trading API — File-Queue Bridge (Python/Flask port of order-api.php)

The MT5 EA polls  GET  /api/mt5/order-api          → receives next pending .req.json
The MT5 EA posts  POST /api/mt5/order-api           → writes .res.json with results
Clients call      GET  /api/mt5/order-api?api_key=… → enqueue, wait, return

Supports:
  • Orders listing with filters (running, pending, closed, profit, loss, symbol, comment)
  • Trade actions (BUY, SELL, BUY_LIMIT, SELL_LIMIT, BUY_STOP, SELL_STOP,
    CLOSE, CLOSE_ALL, CLOSE_LOSS, CLOSE_PROFIT, BREAK_EVEN, BREAK_EVEN_ALL,
    MODIFY_TP, MODIFY_SL, DELETE_ORDER, DELETE_ALL_ORDERS, TRAIL_SL)
  • Trade history (today, last-hour, last-10, last-20, last-7days, last-30days)
  • Profit summary  (today, last-hour, this-week, this-month, last-7days, last-30days)

Version: 1.0 (Python port)
"""

import glob
import json
import os
import time
import uuid
import logging
from datetime import datetime

from flask import Blueprint, request, jsonify

from app.config import API_KEY
from app.database import SessionLocal
from app.models.user import User

logger = logging.getLogger(__name__)

DEBUG_ENABLED = os.getenv("MT5_DEBUG", "false").lower() == "true"

mt5_order_bp = Blueprint("mt5_order", __name__, url_prefix="/api/mt5")

# ── Directories ──────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ORDER_QUEUE_DIR = os.path.join(BASE_DIR, "mt5_order_queue")
DEBUG_FILE = os.path.join(BASE_DIR, "mt5-order-debug.log")

os.makedirs(ORDER_QUEUE_DIR, exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════

def debug_log(message: str):
    if not DEBUG_ENABLED:
        return
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(DEBUG_FILE, "a") as f:
            f.write(f"[{ts}] {message}\n")
    except OSError:
        pass


def authenticate_request(params: dict):
    """Returns None on success, or a (response, status) tuple on failure."""
    api_key = params.get("api_key")
    if not api_key:
        return jsonify({"error": "Missing API key"}), 401

    # Master key
    if api_key == API_KEY:
        return None

    # User key
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.api_key == api_key).first()
        if not user:
            return jsonify({"error": "Invalid API key"}), 401
    finally:
        db.close()
    return None


# ═══════════════════════════════════════════════════════════════════════════
#  Garbage-collect stale queue files (>60 s)
# ═══════════════════════════════════════════════════════════════════════════

def _gc_order_queue():
    now = time.time()
    for pattern in ("*.req.json", "*.res.json"):
        for fpath in glob.glob(os.path.join(ORDER_QUEUE_DIR, pattern)):
            try:
                if os.path.isfile(fpath) and os.path.getmtime(fpath) < now - 60:
                    os.unlink(fpath)
                    sibling = (
                        fpath.replace(".req.json", ".res.json")
                        if fpath.endswith(".req.json")
                        else fpath.replace(".res.json", ".req.json")
                    )
                    if os.path.isfile(sibling):
                        os.unlink(sibling)
            except OSError:
                pass


@mt5_order_bp.before_request
def before_order_request():
    _gc_order_queue()


# ═══════════════════════════════════════════════════════════════════════════
#  Wait for .res.json (shared helper, 30 s timeout like PHP)
# ═══════════════════════════════════════════════════════════════════════════

def _wait_for_response(request_id: str, res_file: str, timeout: int = 30):
    """Block up to *timeout* seconds, polling every 200 ms for .res.json."""
    start = time.time()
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
                debug_log(f"Returning response for request_id={request_id}")
                return jsonify(response)

        time.sleep(0.2)

    debug_log(f"Timeout waiting for response request_id={request_id}")
    return jsonify({"error": "Timeout waiting for MT5 EA response"}), 504


# ═══════════════════════════════════════════════════════════════════════════
#  POST /api/mt5/order-api — EA submits results
# ═══════════════════════════════════════════════════════════════════════════

@mt5_order_bp.route("/order-api", methods=["POST"], strict_slashes=False)
def mt5_order_ea_post():
    request_id = request.form.get("request_id", "")
    request_type = request.form.get("request_type", "")

    if not request_id:
        return jsonify({"error": "Missing request_id"}), 400

    # ── orders ────────────────────────────────────────────────────────────
    if request_type == "orders":
        orders_raw = request.form.get("orders", "")
        if not orders_raw:
            return jsonify({"error": "Missing orders data"}), 400
        try:
            orders = json.loads(orders_raw)
        except (json.JSONDecodeError, TypeError):
            return jsonify({"error": "Invalid orders JSON"}), 400
        if not isinstance(orders, list):
            return jsonify({"error": "Invalid orders JSON"}), 400

        response_data = {
            "request_id": request_id,
            "request_type": "orders",
            "orders": orders,
            "total_orders": len(orders),
        }
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")
        with open(res_file, "w") as f:
            json.dump(response_data, f)
        debug_log(f"EA POST orders response for {request_id} ({len(orders)} orders)")
        return jsonify({"status": "ok"})

    # ── trade ─────────────────────────────────────────────────────────────
    if request_type == "trade":
        action = request.form.get("action", "")
        success = request.form.get("success", "false")
        result = request.form.get("result", "")
        error = request.form.get("error", "")

        response_data = {
            "request_id": request_id,
            "request_type": "trade",
            "action": action,
            "success": success == "true",
            "result": result,
            "error": error,
        }
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")
        with open(res_file, "w") as f:
            json.dump(response_data, f)
        debug_log(f"EA POST trade response for {request_id} action={action} success={success}")
        return jsonify({"status": "ok"})

    # ── history ───────────────────────────────────────────────────────────
    if request_type == "history":
        history_raw = request.form.get("history", "")
        if not history_raw:
            return jsonify({"error": "Missing history data"}), 400
        try:
            history = json.loads(history_raw)
        except (json.JSONDecodeError, TypeError):
            return jsonify({"error": "Invalid history JSON"}), 400
        if not isinstance(history, list):
            return jsonify({"error": "Invalid history JSON"}), 400

        response_data = {
            "request_id": request_id,
            "request_type": "history",
            "history": history,
            "total_records": len(history),
        }
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")
        with open(res_file, "w") as f:
            json.dump(response_data, f)
        debug_log(f"EA POST history response for {request_id} ({len(history)} records)")
        return jsonify({"status": "ok"})

    # ── profit ────────────────────────────────────────────────────────────
    if request_type == "profit":
        profit_raw = request.form.get("profit_data", "")
        if not profit_raw:
            return jsonify({"error": "Missing profit data"}), 400
        try:
            profit_data = json.loads(profit_raw)
        except (json.JSONDecodeError, TypeError):
            return jsonify({"error": "Invalid profit JSON"}), 400
        if not isinstance(profit_data, (dict, list)):
            return jsonify({"error": "Invalid profit JSON"}), 400

        response_data = {
            "request_id": request_id,
            "request_type": "profit",
            "profit_data": profit_data,
        }
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")
        with open(res_file, "w") as f:
            json.dump(response_data, f)
        debug_log(f"EA POST profit response for {request_id}")
        return jsonify({"status": "ok"})

    return jsonify({"error": f"Unknown request_type: {request_type}"}), 400


# ═══════════════════════════════════════════════════════════════════════════
#  GET /api/mt5/order-api — Client requests OR EA polling
# ═══════════════════════════════════════════════════════════════════════════

@mt5_order_bp.route("/order-api", methods=["GET"], strict_slashes=False)
def mt5_order_get():
    params = dict(request.args)

    # ── EA polling (no query params) → return next pending request ────────
    if not params:
        pending = sorted(glob.glob(os.path.join(ORDER_QUEUE_DIR, "*.req.json")))
        if pending:
            fpath = pending[0]
            try:
                with open(fpath, "r") as f:
                    raw = f.read()
                debug_log(f"EA poll returning pending order request: {raw[:200]}")
                os.unlink(fpath)
                return raw, 200, {"Content-Type": "application/json"}
            except OSError:
                pass

        debug_log("EA poll — no pending order requests")
        return jsonify({"message": "No request made yet", "status": "polling"})

    # ── All client requests require authentication ────────────────────────
    auth_err = authenticate_request(params)
    if auth_err:
        return auth_err

    # ── History request ───────────────────────────────────────────────────
    if "history" in params:
        request_id = f"history_{uuid.uuid4().hex}"
        req_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.req.json")
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")

        request_data = {
            "request_id": request_id,
            "request_type": "history",
            "history_type": params["history"],
        }
        with open(req_file, "w") as f:
            json.dump(request_data, f)
        debug_log(f"Client enqueued history request {request_id} type={params['history']}")
        return _wait_for_response(request_id, res_file)

    # ── Profit request ────────────────────────────────────────────────────
    if "profit" in params:
        request_id = f"profit_{uuid.uuid4().hex}"
        req_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.req.json")
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")

        request_data = {
            "request_id": request_id,
            "request_type": "profit",
            "profit_type": params["profit"],
        }
        with open(req_file, "w") as f:
            json.dump(request_data, f)
        debug_log(f"Client enqueued profit request {request_id} type={params['profit']}")
        return _wait_for_response(request_id, res_file)

    # ── Trade action ──────────────────────────────────────────────────────
    if "action" in params:
        request_id = f"trade_{uuid.uuid4().hex}"
        req_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.req.json")
        res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")

        # Price handling
        price = "0"
        if "price" in params:
            price = "0" if params["price"] == "current" else str(params["price"])

        request_data = {
            "request_id": request_id,
            "request_type": "trade",
            "action": params.get("action", ""),
            "symbol": params.get("symbol", ""),
            "volume": str(params.get("volume", "0.01")),
            "sl": str(params.get("sl", "0")),
            "tp": str(params.get("tp", "0")),
            "price": price,
            "ticket": str(params.get("ticket", "0")),
            "new_value": str(params.get("new_value", "0")),
        }
        with open(req_file, "w") as f:
            json.dump(request_data, f)
        debug_log(f"Client enqueued trade request {request_id} action={request_data['action']} symbol={request_data['symbol']}")
        return _wait_for_response(request_id, res_file)

    # ── Orders request (default for authenticated requests) ───────────────
    request_id = f"orders_{uuid.uuid4().hex}"
    req_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.req.json")
    res_file = os.path.join(ORDER_QUEUE_DIR, f"{request_id}.res.json")

    request_data = {
        "request_id": request_id,
        "request_type": "orders",
    }

    # Order filters
    for key in ("filter_running", "filter_pending", "filter_closed",
                "filter_profit", "filter_loss"):
        if params.get(key) == "true":
            request_data[key] = True

    if params.get("filter_symbol"):
        request_data["filter_symbol"] = params["filter_symbol"]
    if params.get("filter_comment"):
        request_data["filter_comment"] = params["filter_comment"]

    with open(req_file, "w") as f:
        json.dump(request_data, f)
    debug_log(f"Client enqueued orders request {request_id}")
    return _wait_for_response(request_id, res_file)
