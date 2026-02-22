"""
MT5 TMP (Tool Matching Protocol) — HTTP Routes

Completely separate TMP instance for MetaTrader 5 tools.
Uses its own FAISS index that only contains mt5_* category tools.

Endpoints:
  POST /mt5-tmp/search          — Search MT5 tools by natural language query
  GET  /mt5-tmp/tools           — List all registered MT5 tools
  POST /mt5-tmp/tools           — Register a new MT5 tool
  PUT  /mt5-tmp/tools/<name>    — Update an MT5 tool
  DELETE /mt5-tmp/tools/<name>  — Delete an MT5 tool
  POST /mt5-tmp/reindex         — Recompute all MT5 embeddings
  GET  /mt5-tmp/status          — MT5 TMP system status
"""

import logging
from flask import Blueprint, request, jsonify, g

from app.database import SessionLocal
from app.models.tmp_tool import TMPTool
from app.tmp_embeddings import (
    compute_embedding,
    compute_embeddings_batch,
    build_tool_embedding_text,
)
from app.mt5_tmp_embeddings import (
    get_mt5_faiss_index,
    rebuild_mt5_faiss_index,
    get_mt5_provider_info,
)

log = logging.getLogger("mt5-tmp-server")

mt5_tmp_bp = Blueprint("mt5_tmp", __name__, url_prefix="/mt5-tmp")


# ─── Helper ──────────────────────────────────────────────────────────────────

def _get_db():
    return SessionLocal()


def _mt5_query(db):
    """Return a query scoped to MT5 tools only (category starts with mt5_)."""
    return db.query(TMPTool).filter(TMPTool.category.like("mt5_%"))


def _resolve_api_key():
    """Check for API key in X-API-Key header OR ?api_key= query param."""
    from app.config import API_KEY
    from app.models.user import User

    key = request.headers.get("X-API-Key") or request.args.get("api_key")
    if not key:
        if request.is_json:
            body = request.get_json(silent=True) or {}
            key = body.get("api_key")

    if not key:
        return None, None, (jsonify({"error": "Missing API key. Send X-API-Key header or ?api_key= param."}), 401)

    db = _get_db()
    try:
        user = db.query(User).filter(User.api_key == key).first()
        if not user:
            return None, None, (jsonify({"error": "Invalid API key."}), 401)
        return key, user.id, None
    finally:
        db.close()


def _get_connection_context():
    """Build connection context for MT5 TMP responses."""
    api_key = getattr(g, "mt5_tmp_api_key", None)
    base_url = request.host_url.rstrip("/")
    return {
        "base_url": base_url,
        "api_key": api_key or "your_api_key_here",
        "platform": "mt5",
    }


@mt5_tmp_bp.before_request
def _mt5_tmp_require_api_key():
    """Protect ALL MT5 TMP endpoints with API key authentication."""
    key, user_id, error = _resolve_api_key()
    if error:
        return error
    g.mt5_tmp_api_key = key
    g.mt5_tmp_user_id = user_id


# ═══════════════════════════════════════════════════════════════════════════════
# SEARCH — The core MT5 TMP endpoint
# ═══════════════════════════════════════════════════════════════════════════════


@mt5_tmp_bp.route("/search", methods=["POST", "GET"])
def mt5_tmp_search():
    """
    Search for the most relevant MT5 tools based on a natural language query.

    POST JSON body or GET query params:
      query (required):  What the agent wants to do (natural language)
      top_k (optional):  Number of results to return (default: 5, max: 20)
      threshold (optional): Minimum similarity score 0-1 (default: 0.3)
      category (optional): Filter by category before ranking (within mt5_* scope)

    Returns:
      {
        "query": "...",
        "tools": [
          {"name": "...", "description": "...", "score": 0.93, ...},
          ...
        ],
        "count": 5,
        "provider": "local",
        "platform": "mt5"
      }
    """
    if request.method == "POST" and request.is_json:
        data = request.get_json()
    else:
        data = request.args.to_dict()

    query = data.get("query", "").strip()
    if not query:
        return jsonify({"error": "Missing 'query' parameter"}), 400

    top_k = min(int(data.get("top_k", 5)), 20)
    threshold = float(data.get("threshold", 0.15))
    category = data.get("category", "").strip() or None

    try:
        # Ensure MT5 FAISS index is built
        idx = get_mt5_faiss_index()
        if not idx.is_built:
            idx = rebuild_mt5_faiss_index()

        if not idx.is_built:
            return jsonify({
                "query": query,
                "tools": [],
                "count": 0,
                "message": "No MT5 tools registered yet. Run mt5_tmp_seed_tools.py to seed.",
                "provider": get_mt5_provider_info()["provider"],
                "platform": "mt5",
            })

        # FAISS search
        results = idx.search(query, top_k=top_k, threshold=threshold, category=category)

        # Build slim response — only the fields an agent needs to call the tool
        conn = _get_connection_context()
        slim_tools = []
        for tool in results:
            params = tool.get("parameters") or {}
            required = []
            optional = []
            param_details = {}  # name -> description (so LLM knows valid values)
            for pname, pinfo in params.items():
                if isinstance(pinfo, dict):
                    desc = pinfo.get("description", "")
                    if pinfo.get("required"):
                        required.append(pname)
                    else:
                        optional.append(pname)
                    if desc and pname != "api_key":
                        param_details[pname] = desc
                else:
                    optional.append(pname)

            endpoint = tool.get("endpoint", "")
            sample_url = ""
            if endpoint:
                sample_parts = [f"{conn['base_url']}{endpoint}?"]
                for rp in required:
                    if rp == "api_key":
                        sample_parts.append(f"api_key={conn['api_key']}")
                    else:
                        sample_parts.append(f"{rp}={{YOUR_{rp.upper()}}}")
                sample_url = sample_parts[0] + "&".join(sample_parts[1:])

            slim_tools.append({
                "description": tool.get("description", ""),
                "endpoint": endpoint,
                "method": tool.get("method", "GET"),
                "required": required,
                "optional": optional,
                "parameters": param_details,
                "parameter_values": tool.get("parameter_values") or {},
                "sample_url": sample_url,
                "score": tool.get("score", 0),
            })

        return jsonify({
            "query": query,
            "tools": slim_tools,
            "count": len(slim_tools),
            "provider": get_mt5_provider_info()["provider"],
            "platform": "mt5",
            "connection": _get_connection_context(),
        })

    except Exception as e:
        log.exception("MT5 TMP search error")
        return jsonify({"error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════════════


@mt5_tmp_bp.route("/tools", methods=["GET"])
def mt5_tmp_list_tools():
    """List all registered MT5 TMP tools."""
    category = request.args.get("category")
    search = request.args.get("search", "").strip()

    db = _get_db()
    try:
        q = _mt5_query(db)
        if category:
            q = q.filter(TMPTool.category.ilike(category))
        tools = q.order_by(TMPTool.name).all()

        results = []
        for t in tools:
            d = t.to_dict()
            if search and search.lower() not in (t.name + " " + t.description).lower():
                continue
            d["has_embedding"] = t.embedding is not None and len(t.embedding or []) > 0
            results.append(d)

        return jsonify({
            "tools": results,
            "count": len(results),
            "provider": get_mt5_provider_info(),
            "platform": "mt5",
            "connection": _get_connection_context(),
        })
    finally:
        db.close()


@mt5_tmp_bp.route("/tools", methods=["POST"])
def mt5_tmp_register_tool():
    """Register a new MT5 tool in the TMP registry."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    name = data.get("name", "").strip()
    description = data.get("description", "").strip()

    if not name or not description:
        return jsonify({"error": "Both 'name' and 'description' are required"}), 400

    # Ensure category starts with mt5_
    category = data.get("category", "mt5_general")
    if not category.startswith("mt5_"):
        category = f"mt5_{category}"

    auto_embed = data.get("auto_embed", True)

    db = _get_db()
    try:
        existing = db.query(TMPTool).filter(TMPTool.name.ilike(name)).first()
        if existing:
            return jsonify({"error": f"Tool '{name}' already exists. Use PUT to update."}), 409

        embedding_text = build_tool_embedding_text(
            name=name,
            description=description,
            parameters=data.get("parameters"),
            examples=data.get("examples"),
            tags=data.get("tags"),
            category=category,
        )

        embedding = None
        if auto_embed:
            try:
                embedding = compute_embedding(embedding_text)
            except Exception as e:
                log.warning(f"Failed to compute embedding for {name}: {e}")

        tool = TMPTool(
            name=name,
            description=description,
            parameters=data.get("parameters"),
            category=category,
            tags=data.get("tags"),
            examples=data.get("examples"),
            endpoint=data.get("endpoint"),
            method=data.get("method", "GET"),
            embedding=embedding,
            embedding_text=embedding_text,
        )
        db.add(tool)
        db.commit()

        rebuild_mt5_faiss_index()

        return jsonify({
            "message": f"MT5 tool '{name}' registered successfully",
            "tool": tool.to_dict(),
            "has_embedding": embedding is not None,
        }), 201

    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@mt5_tmp_bp.route("/tools/<name>", methods=["PUT"])
def mt5_tmp_update_tool(name: str):
    """Update an existing MT5 tool's definition and re-embed."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    db = _get_db()
    try:
        tool = _mt5_query(db).filter(TMPTool.name.ilike(name)).first()
        if not tool:
            return jsonify({"error": f"MT5 tool '{name}' not found"}), 404

        if "description" in data:
            tool.description = data["description"]
        if "parameters" in data:
            tool.parameters = data["parameters"]
        if "category" in data:
            cat = data["category"]
            tool.category = cat if cat.startswith("mt5_") else f"mt5_{cat}"
        if "tags" in data:
            tool.tags = data["tags"]
        if "examples" in data:
            tool.examples = data["examples"]
        if "endpoint" in data:
            tool.endpoint = data["endpoint"]
        if "method" in data:
            tool.method = data["method"]

        embedding_text = build_tool_embedding_text(
            name=tool.name,
            description=tool.description,
            parameters=tool.parameters,
            examples=tool.examples,
            tags=tool.tags,
            category=tool.category,
        )
        tool.embedding_text = embedding_text
        try:
            tool.embedding = compute_embedding(embedding_text)
        except Exception as e:
            log.warning(f"Failed to recompute embedding for {name}: {e}")

        db.commit()
        rebuild_mt5_faiss_index()

        return jsonify({
            "message": f"MT5 tool '{name}' updated",
            "tool": tool.to_dict(),
        })

    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@mt5_tmp_bp.route("/tools/<name>", methods=["DELETE"])
def mt5_tmp_delete_tool(name: str):
    """Delete an MT5 tool from the registry."""
    db = _get_db()
    try:
        tool = _mt5_query(db).filter(TMPTool.name.ilike(name)).first()
        if not tool:
            return jsonify({"error": f"MT5 tool '{name}' not found"}), 404

        db.delete(tool)
        db.commit()
        rebuild_mt5_faiss_index()

        return jsonify({"message": f"MT5 tool '{name}' deleted"})
    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# BATCH + REINDEX
# ═══════════════════════════════════════════════════════════════════════════════


@mt5_tmp_bp.route("/tools/batch", methods=["POST"])
def mt5_tmp_register_batch():
    """Register multiple MT5 tools at once."""
    data = request.get_json()
    if not data or "tools" not in data:
        return jsonify({"error": "JSON body with 'tools' array required"}), 400

    tools_data = data["tools"]
    if not tools_data:
        return jsonify({"error": "Empty tools array"}), 400

    db = _get_db()
    try:
        texts = []
        valid_tools = []
        for td in tools_data:
            name = td.get("name", "").strip()
            description = td.get("description", "").strip()
            if not name or not description:
                continue

            # Ensure mt5_ category
            cat = td.get("category", "mt5_general")
            if not cat.startswith("mt5_"):
                cat = f"mt5_{cat}"
            td["category"] = cat

            embedding_text = build_tool_embedding_text(
                name=name,
                description=description,
                parameters=td.get("parameters"),
                examples=td.get("examples"),
                tags=td.get("tags"),
                category=cat,
            )
            texts.append(embedding_text)
            valid_tools.append((td, embedding_text))

        embeddings = []
        if texts:
            try:
                embeddings = compute_embeddings_batch(texts)
            except Exception as e:
                log.warning(f"Batch embedding failed: {e}")
                embeddings = [None] * len(texts)

        registered = 0
        for i, (td, embedding_text) in enumerate(valid_tools):
            name = td["name"].strip()
            existing = db.query(TMPTool).filter(TMPTool.name.ilike(name)).first()
            if existing:
                existing.description = td.get("description", existing.description)
                existing.parameters = td.get("parameters", existing.parameters)
                existing.category = td.get("category", existing.category)
                existing.tags = td.get("tags", existing.tags)
                existing.examples = td.get("examples", existing.examples)
                existing.endpoint = td.get("endpoint", existing.endpoint)
                existing.method = td.get("method", existing.method)
                existing.embedding_text = embedding_text
                if embeddings and i < len(embeddings) and embeddings[i]:
                    existing.embedding = embeddings[i]
            else:
                tool = TMPTool(
                    name=name,
                    description=td.get("description", ""),
                    parameters=td.get("parameters"),
                    category=td.get("category"),
                    tags=td.get("tags"),
                    examples=td.get("examples"),
                    endpoint=td.get("endpoint"),
                    method=td.get("method", "GET"),
                    embedding=embeddings[i] if (embeddings and i < len(embeddings)) else None,
                    embedding_text=embedding_text,
                )
                db.add(tool)
            registered += 1

        db.commit()
        rebuild_mt5_faiss_index()

        return jsonify({
            "message": f"Batch complete: {registered} MT5 tools registered/updated",
            "registered": registered,
            "total_submitted": len(tools_data),
        }), 201

    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@mt5_tmp_bp.route("/reindex", methods=["POST"])
def mt5_tmp_reindex():
    """Recompute embeddings for all MT5 tools."""
    db = _get_db()
    try:
        tools = _mt5_query(db).all()
        if not tools:
            return jsonify({"message": "No MT5 tools to reindex", "count": 0})

        texts = []
        for t in tools:
            text = build_tool_embedding_text(
                name=t.name,
                description=t.description,
                parameters=t.parameters,
                examples=t.examples,
                tags=t.tags,
                category=t.category,
            )
            t.embedding_text = text
            texts.append(text)

        embeddings = compute_embeddings_batch(texts)
        for i, t in enumerate(tools):
            if i < len(embeddings):
                t.embedding = embeddings[i]

        db.commit()
        idx = rebuild_mt5_faiss_index()

        return jsonify({
            "message": f"Reindexed {len(tools)} MT5 tools",
            "count": len(tools),
            "faiss_vectors": idx.total_vectors,
            "provider": get_mt5_provider_info(),
        })

    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# STATUS
# ═══════════════════════════════════════════════════════════════════════════════


@mt5_tmp_bp.route("/status", methods=["GET"])
def mt5_tmp_status():
    """MT5 TMP system status — tool count, embedding info, health."""
    db = _get_db()
    try:
        total = _mt5_query(db).count()
        embedded = _mt5_query(db).filter(TMPTool.embedding.isnot(None)).count()
        categories = _mt5_query(db).with_entities(TMPTool.category).distinct().all()
        cat_list = [c[0] for c in categories if c[0]]

        return jsonify({
            "protocol": "TMP (Tool Matching Protocol)",
            "platform": "MetaTrader 5",
            "version": "1.0",
            "status": "active",
            "tools": {
                "total": total,
                "embedded": embedded,
                "unembedded": total - embedded,
            },
            "categories": cat_list,
            "embedding": get_mt5_provider_info(),
            "connection": _get_connection_context(),
            "endpoints": {
                "search": "POST /mt5-tmp/search",
                "list_tools": "GET /mt5-tmp/tools",
                "register_tool": "POST /mt5-tmp/tools",
                "register_batch": "POST /mt5-tmp/tools/batch",
                "update_tool": "PUT /mt5-tmp/tools/<name>",
                "delete_tool": "DELETE /mt5-tmp/tools/<name>",
                "reindex": "POST /mt5-tmp/reindex",
                "status": "GET /mt5-tmp/status",
            },
        })
    finally:
        db.close()
