"""
rag/retriever.py — Chroma retrieval for clinical guidelines.

Called by the rag_retrieval LangGraph node when use_rag=True.
Queries one Chroma collection per abnormal-lab domain and returns
both raw chunks (for evaluation citation checks) and a formatted
prompt block (for the summariser).
"""

import logging
from typing import Tuple

logger = logging.getLogger(__name__)

# Domain → Chroma collection name mapping
_DOMAIN_COLLECTION: dict[str, str] = {
    "anemia": "kdoqi_anemia",
    "adequacy": "kdoqi_adequacy",
    "mbd": "kdigo_mbd",
    "access": "kdoqi_access",
    "electrolytes": "kdigo_electrolytes",
    "nutrition": "kdigo_nutrition",
}


def retrieve_guidelines(
    abnormal_labs: list[dict],
    chroma_db_path: str,
    top_k: int = 3,
    embedding_model: str = "all-MiniLM-L6-v2",
) -> Tuple[list[dict], str]:
    """
    Query Chroma per abnormal-lab domain.

    Args:
        abnormal_labs: list of dicts with keys name, value, unit, domain, severity
        chroma_db_path: path to the persisted Chroma DB directory
        top_k: number of chunks to retrieve per domain
        embedding_model: sentence-transformers model name

    Returns:
        (guideline_chunks, guideline_context)
        - guideline_chunks: list of raw chunk dicts for evaluator
        - guideline_context: formatted string block for the summariser prompt
    """
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    from rag.query_builder import build_queries

    client = chromadb.PersistentClient(
        path=chroma_db_path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )

    queries = build_queries(abnormal_labs)
    all_chunks: list[dict] = []
    context_blocks: list[str] = []

    for q in queries:
        domain = q["domain"]
        query_text = q["query"]
        collection_name = _DOMAIN_COLLECTION.get(domain)

        if not collection_name:
            logger.warning("retriever: no collection mapped for domain=%s", domain)
            continue

        try:
            collection = client.get_collection(name=collection_name)
        except Exception:
            logger.warning(
                "retriever: collection %s not found — skipping domain=%s",
                collection_name,
                domain,
            )
            continue

        results = collection.query(
            query_texts=[query_text],
            n_results=top_k,
            where={"domain": domain},
        )

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        ids = results.get("ids", [[]])[0]

        for doc_text, meta, chunk_id in zip(documents, metadatas, ids):
            chunk = {
                "id": chunk_id,
                "domain": domain,
                "text": doc_text,
                "guideline": meta.get("guideline", ""),
                "section": meta.get("section", ""),
                "grade": meta.get("grade", ""),
                "clinical_action": meta.get("clinical_action", ""),
            }
            all_chunks.append(chunk)

            # Format for prompt injection
            header = (
                f"[{meta.get('guideline', '')} | "
                f"Section {meta.get('section', '')} | "
                f"Grade {meta.get('grade', 'N/A')}]"
            )
            action_line = ""
            if meta.get("clinical_action"):
                action_line = f"\nClinical action: {meta['clinical_action']}"
            context_blocks.append(f"{header}\n{doc_text}{action_line}")

    guideline_context = "\n\n".join(context_blocks) if context_blocks else ""

    logger.info(
        "retriever: retrieved %d chunks across %d queries",
        len(all_chunks),
        len(queries),
    )
    return all_chunks, guideline_context
