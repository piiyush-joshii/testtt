"""
pipeline/nodes/rag_retrieval.py — Chroma guideline retrieval (conditional).

This node only executes when use_rag=True. When use_rag=False the graph
bypasses this node via a conditional edge and guideline_context remains "".

Sets: state["guideline_context"] and state["guideline_chunks"]

No dedicated audit columns — timing is absorbed into llm_summarization.
"""

import logging

from pipeline.state import PipelineState
from config import get_settings

logger = logging.getLogger(__name__)


def rag_retrieval_node(state: PipelineState) -> dict:
    """
    Query Chroma collections per abnormal-lab domain.

    When RAG dependencies are not installed or Chroma DB is not initialised,
    this node logs a warning and returns empty context gracefully.
    """
    logger.info("rag_retrieval: patient_id=%s", state["patient_id"])

    settings = get_settings()
    abnormal_labs = state.get("abnormal_labs", [])

    if not abnormal_labs:
        logger.info("rag_retrieval: no abnormal labs — skipping retrieval")
        return {"guideline_context": "", "guideline_chunks": []}

    try:
        from rag.retriever import retrieve_guidelines
    except ImportError:
        logger.warning(
            "rag_retrieval: RAG dependencies not installed "
            "(chromadb / sentence-transformers). Returning empty context."
        )
        return {"guideline_context": "", "guideline_chunks": []}

    try:
        guideline_chunks, guideline_context = retrieve_guidelines(
            abnormal_labs=abnormal_labs,
            chroma_db_path=settings.chroma_db_path,
            top_k=settings.chroma_top_k,
            embedding_model=settings.rag_embedding_model,
        )
        logger.info(
            "rag_retrieval: retrieved %d chunks across %d domains",
            len(guideline_chunks),
            len(set(c.get("domain", "") for c in guideline_chunks)),
        )
        return {
            "guideline_context": guideline_context,
            "guideline_chunks": guideline_chunks,
        }

    except Exception as exc:
        logger.error("rag_retrieval: FAILED — %s. Returning empty context.", exc)
        return {"guideline_context": "", "guideline_chunks": []}
