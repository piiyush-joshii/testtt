"""
rag/ingest.py — One-time ingestion of KDOQI/KDIGO guideline PDFs into Chroma.

Usage:
    python rag/ingest.py                          # ingest all
    python rag/ingest.py --collection kdoqi_anemia # single collection
    python rag/ingest.py --reset --collection kdigo_mbd  # reset + re-ingest
    python rag/ingest.py --reset-all               # wipe everything and re-ingest

Requires: pip install chromadb sentence-transformers pdfplumber
"""

import argparse
import logging
import os
import re

logger = logging.getLogger(__name__)

# Domain → (collection_name, list of PDF filenames to ingest)
DOMAIN_MAP: dict[str, dict] = {
    "anemia": {
        "collection": "kdoqi_anemia",
        "domain": "anemia",
        "biomarkers": ["hemoglobin", "ferritin", "TSAT", "ESA", "IV iron"],
    },
    "adequacy": {
        "collection": "kdoqi_adequacy",
        "domain": "adequacy",
        "biomarkers": ["Kt/V", "URR", "session length"],
    },
    "mbd": {
        "collection": "kdigo_mbd",
        "domain": "mbd",
        "biomarkers": ["PTH", "phosphorus", "calcium", "vitamin D", "cinacalcet"],
    },
    "access": {
        "collection": "kdoqi_access",
        "domain": "access",
        "biomarkers": ["AV fistula", "AV graft", "CVC", "thrombosis"],
    },
    "electrolytes": {
        "collection": "kdigo_electrolytes",
        "domain": "electrolytes",
        "biomarkers": ["potassium", "bicarbonate", "sodium"],
    },
    "nutrition": {
        "collection": "kdigo_nutrition",
        "domain": "nutrition",
        "biomarkers": ["albumin", "BMI", "protein"],
    },
}


def _extract_text_from_pdf(pdf_path: str) -> str:
    """Extract text from a PDF using pdfplumber."""
    import pdfplumber

    text_parts: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n\n".join(text_parts)


def _chunk_text(text: str, min_tokens: int = 80, max_tokens: int = 450) -> list[str]:
    """
    Split text into chunks by section/recommendation boundaries.
    Never split a recommendation from its rationale.
    """
    # Split on section headers (e.g. "Section 2.1", "Recommendation 3.2")
    sections = re.split(
        r"(?=(?:Section|Recommendation|Chapter|CHAPTER)\s+\d)",
        text,
        flags=re.IGNORECASE,
    )

    chunks: list[str] = []
    for section in sections:
        words = section.split()
        if len(words) < min_tokens:
            # Too short — merge with previous chunk if possible
            if chunks:
                chunks[-1] = chunks[-1] + "\n" + section
            else:
                chunks.append(section)
        elif len(words) > max_tokens:
            # Too long — split by paragraphs
            paragraphs = section.split("\n\n")
            current = ""
            for para in paragraphs:
                if len((current + " " + para).split()) <= max_tokens:
                    current = (current + "\n\n" + para).strip()
                else:
                    if current:
                        chunks.append(current)
                    current = para
            if current:
                chunks.append(current)
        else:
            chunks.append(section)

    return [c.strip() for c in chunks if c.strip()]


def ingest_collection(
    domain_key: str,
    guidelines_dir: str,
    chroma_db_path: str,
    embedding_model: str,
    reset: bool = False,
) -> int:
    """
    Ingest all PDFs in guidelines_dir that match the domain into a Chroma
    collection.  Returns the number of chunks ingested.
    """
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    domain_info = DOMAIN_MAP.get(domain_key)
    if not domain_info:
        logger.error("Unknown domain key: %s", domain_key)
        return 0

    collection_name = domain_info["collection"]
    domain = domain_info["domain"]

    client = chromadb.PersistentClient(
        path=chroma_db_path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )

    if reset:
        try:
            client.delete_collection(name=collection_name)
            logger.info("Deleted existing collection: %s", collection_name)
        except Exception:
            pass  # Collection didn't exist

    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"domain": domain},
    )

    # Find PDFs matching this domain
    pdf_files = [
        f
        for f in os.listdir(guidelines_dir)
        if f.lower().endswith(".pdf")
        and domain_key.replace("_", "") in f.lower().replace("_", "")
    ]

    if not pdf_files:
        logger.warning("No PDFs found for domain=%s in %s", domain_key, guidelines_dir)
        return 0

    total_chunks = 0
    for pdf_file in pdf_files:
        pdf_path = os.path.join(guidelines_dir, pdf_file)
        logger.info("Ingesting %s → %s", pdf_file, collection_name)

        text = _extract_text_from_pdf(pdf_path)
        chunks = _chunk_text(text)

        ids = []
        documents = []
        metadatas = []

        for i, chunk in enumerate(chunks):
            chunk_id = f"{domain_key}_{pdf_file}_{i}"
            ids.append(chunk_id)
            documents.append(chunk)
            metadatas.append({
                "domain": domain,
                "source_pdf": pdf_file,
                "guideline": domain_key,
                "section": str(i),
                "grade": "N/A",
                "clinical_action": "",
            })

        if ids:
            collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            total_chunks += len(ids)
            logger.info("Ingested %d chunks from %s", len(ids), pdf_file)

    return total_chunks


def main():
    """CLI entry point for guideline ingestion."""
    parser = argparse.ArgumentParser(description="Ingest KDOQI/KDIGO guidelines into Chroma")
    parser.add_argument(
        "--collection",
        type=str,
        help="Specific collection to ingest (e.g. kdoqi_anemia)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset the specified collection before ingesting",
    )
    parser.add_argument(
        "--reset-all",
        action="store_true",
        help="Reset ALL collections and re-ingest everything",
    )
    args = parser.parse_args()

    logging.basicConfig(level="INFO")

    from config import get_settings
    settings = get_settings()

    os.makedirs(settings.guidelines_dir, exist_ok=True)
    os.makedirs(settings.chroma_db_path, exist_ok=True)

    if args.collection:
        # Find the domain key for this collection name
        domain_key = None
        for key, info in DOMAIN_MAP.items():
            if info["collection"] == args.collection:
                domain_key = key
                break
        if domain_key is None:
            print(f"Unknown collection: {args.collection}")
            print(f"Available: {[v['collection'] for v in DOMAIN_MAP.values()]}")
            return

        count = ingest_collection(
            domain_key=domain_key,
            guidelines_dir=settings.guidelines_dir,
            chroma_db_path=settings.chroma_db_path,
            embedding_model=settings.rag_embedding_model,
            reset=args.reset or args.reset_all,
        )
        print(f"Done — {count} chunks ingested into {args.collection}")
    else:
        # Ingest all domains
        total = 0
        for key in DOMAIN_MAP:
            count = ingest_collection(
                domain_key=key,
                guidelines_dir=settings.guidelines_dir,
                chroma_db_path=settings.chroma_db_path,
                embedding_model=settings.rag_embedding_model,
                reset=args.reset_all,
            )
            total += count
        print(f"Done — {total} total chunks ingested across all domains")


if __name__ == "__main__":
    main()
