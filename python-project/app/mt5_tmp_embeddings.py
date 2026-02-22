"""
MT5 TMP Embedding Engine — Separate FAISS index for MetaTrader 5 tools.

Mirrors the TradeLocker TMP embedding engine but maintains its own
FAISS index that only contains MT5 tools (category starts with 'mt5_').

Uses the same embedding functions from tmp_embeddings — only the index
and rebuild logic are separate.
"""

import logging
from typing import Optional

from app.tmp_embeddings import (
    FAISSToolIndex,
    compute_embedding,
    compute_embeddings_batch,
    build_tool_embedding_text,
    get_provider_info as _get_provider_info,
)

log = logging.getLogger("mt5-tmp-embeddings")

# ─── Global MT5 Index Instance ──────────────────────────────────────────────

_mt5_faiss_index = FAISSToolIndex()


def get_mt5_faiss_index() -> FAISSToolIndex:
    """Get the global MT5 FAISS index instance."""
    return _mt5_faiss_index


def rebuild_mt5_faiss_index() -> FAISSToolIndex:
    """Rebuild the MT5 FAISS index from the database (mt5_* categories only)."""
    global _mt5_faiss_index
    from app.database import SessionLocal
    from app.models.tmp_tool import TMPTool

    db = SessionLocal()
    try:
        tools = db.query(TMPTool).filter(TMPTool.category.like("mt5_%")).all()
        tool_dicts = []
        for t in tools:
            tool_dicts.append({
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
                "parameter_values": t.parameter_values,
                "category": t.category,
                "tags": t.tags,
                "examples": t.examples,
                "endpoint": t.endpoint,
                "method": t.method,
            })

        _mt5_faiss_index = FAISSToolIndex()
        if tool_dicts:
            _mt5_faiss_index.build(tool_dicts)
        return _mt5_faiss_index
    finally:
        db.close()


def get_mt5_provider_info() -> dict:
    """Get provider info for the MT5 FAISS index."""
    idx = get_mt5_faiss_index()
    base = _get_provider_info()
    base["index_built"] = idx.is_built
    base["total_vectors"] = idx.total_vectors
    base["tools_indexed"] = idx.tool_count
    base["scope"] = "mt5"
    return base
