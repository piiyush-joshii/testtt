"""
config.py — Central configuration for the Dialysis Summarization pipeline.

ENV controls the LLM backend:
    ENV=dev  → Groq (llama-3.3-70b-versatile)  — for local development
    ENV=prod → Azure OpenAI (gpt-4.1)           — for production / enterprise

All other settings are loaded from .env via Pydantic BaseSettings.
This object is the single source of truth for all feature flags.

Usage in pipeline nodes:
    from config import get_settings
    settings = get_settings()

Usage in FastAPI:
    from config import get_settings
    from fastapi import Depends

    @app.get("/summary/{patient_id}")
    async def get_summary(patient_id: int, settings=Depends(get_settings)):
        ...
"""

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import Literal


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Environment ───────────────────────────────────────────────────────────
    # "dev"  → Groq LLM, local SQLite, no Azure dependencies
    # "prod" → Azure OpenAI GPT-4.1, Azure SQL (swap db_path for azure_sql_conn)
    env: Literal["dev", "prod"] = "dev"

    # ── API metadata ──────────────────────────────────────────────────────────
    app_name: str = "Dialysis Clinical Summarization API"
    app_version: str = "0.1.0"
    pipeline_version: str = "0.1.0"   # written to patient_summaries + audit rows
    debug: bool = False

    # ── LLM — Dev (Groq) ──────────────────────────────────────────────────────
    # Used when ENV=dev
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # ── LLM — Prod (Azure OpenAI) ─────────────────────────────────────────────
    # Used when ENV=prod
    # Model: gpt-4.1 (released April 2025)
    #   - 1M token context window
    #   - GA (not preview) — safe for production
    #   - Best instruction following and agentic workflow performance on Azure
    #   - Same API interface as gpt-4o (no code changes needed)
    # API version: 2025-04-01-preview is the latest that supports gpt-4.1
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""         # e.g. https://your-resource.openai.azure.com/
    azure_openai_deployment: str = "gpt-4.1"
    azure_openai_api_version: str = "2025-04-01-preview"

    # Per-stage temperatures (same regardless of dev/prod)
    llm_temp_summarizer: float = 0.1
    llm_temp_short_summary: float = 0.2
    llm_temp_evaluator: float = 0.0

    # Per-stage max tokens
    llm_max_tokens_summary: int = 4096
    llm_max_tokens_short: int = 512
    llm_max_tokens_eval: int = 2048

    # Retry config (for LLM calls inside nodes, before LangGraph retry kicks in)
    llm_max_retries: int = 3
    llm_retry_delay_seconds: float = 2.0

    # ── Database ──────────────────────────────────────────────────────────────
    # SQLite path — contains clinical tables + all audit/output tables
    db_path: str = "db/dialysis.db"

    # Azure SQL (production — leave blank for PoC)
    # When set, db.py will use pyodbc instead of sqlite3
    azure_sql_conn: str = ""

    # ── Pipeline ──────────────────────────────────────────────────────────────
    # Default lookback window (overridden per-patient by patient_pipeline_config)
    lookback_days: int = 60

    # Default retry threshold (overridden per-patient by patient_pipeline_config)
    default_retry_threshold: int = 3

    # Log level
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Output file directory (only used when write_output_files=True)
    output_dir: str = "output/"

    # ─────────────────────────────────────────────────────────────────────────
    # FEATURE FLAGS
    # ─────────────────────────────────────────────────────────────────────────

    # ── RAG: KDOQI/KDIGO Guideline Retrieval ─────────────────────────────────
    # Global default — overridden per patient by patient_pipeline_config.use_rag
    #
    # true  → rag_retrieval LangGraph node runs after run_lab_analysis;
    #         Chroma queried per abnormal domain (top_k=3 chunks);
    #         guideline_context injected into summarizer prompt;
    #         LLM recommendations cite guideline IDs + evidence grades;
    #         evaluator also verifies citation accuracy.
    #         Requires: chromadb, sentence-transformers, pdfplumber
    #         Requires: python rag/ingest.py run once after placing PDFs in guidelines/
    #
    # false → rag_retrieval node bypassed via LangGraph conditional edge;
    #         chromadb/sentence-transformers NOT imported;
    #         summarizer uses hardcoded KDOQI/KDIGO thresholds from system prompt only
    use_rag: bool = False

    # RAG settings (only read when use_rag=True)
    chroma_db_path: str = "guidelines/chroma_db/"
    chroma_top_k: int = 3
    rag_embedding_model: str = "all-MiniLM-L6-v2"
    guidelines_dir: str = "guidelines/"

    # ── Evaluation ────────────────────────────────────────────────────────────
    # true  → evaluation LangGraph node runs after llm_summarization;
    #         uses LLM call #3 (temp=0.0) to independently QA the summary;
    #         result stored in patient_summary_evaluation.overall_grade;
    #         full JSON stored in patient_summaries.evaluation_json.
    #         When use_rag=True, also verifies guideline citation accuracy.
    #
    # false → node skipped; overall_grade = "SKIPPED" in evaluation table;
    #         patient_summaries.evaluation_json = NULL
    use_evaluation: bool = True

    # ── Short Summary ─────────────────────────────────────────────────────────
    # true  → LLM call #2 generates 120-180 word mobile-friendly narrative;
    #         stored in patient_summaries.short_summary;
    #         returned in API response under "short_summary" key.
    #
    # false → skipped; patient_summaries.short_summary = NULL
    use_short_summary: bool = True

    # ── File Output ───────────────────────────────────────────────────────────
    # true  → also writes output/{patient_id}_summary.json,
    #         output/{patient_id}_short.txt, output/{patient_id}_eval.json.
    #         Useful for debugging. Disable for Azure Function deployments.
    #
    # false → DB write only
    write_output_files: bool = True


@lru_cache
def get_settings() -> Settings:
    """
    Cached Settings singleton — .env is read once per process.
    To reload in tests: get_settings.cache_clear()
    """
    return Settings()
