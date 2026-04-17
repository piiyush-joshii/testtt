"""
pipeline/graph.py — LangGraph StateGraph definition.

Assembles all pipeline nodes into a compiled graph with conditional edges
for RAG branching, error handling, and retry logic.
"""

from langgraph.graph import StateGraph, END

from pipeline.state import PipelineState
from pipeline.nodes.load_patient_config import load_patient_config_node
from pipeline.nodes.data_structuring import data_structuring_node
from pipeline.nodes.lab_analysis import lab_analysis_node
from pipeline.nodes.rag_retrieval import rag_retrieval_node
from pipeline.nodes.llm_summarization import llm_summarization_node
from pipeline.nodes.finalize import finalize_node
from pipeline.nodes.error_handler import error_handler_node


def should_run_rag(state: PipelineState) -> str:
    """Conditional edge: route to rag_retrieval or skip to llm_summarization."""
    return "rag_retrieval" if state.get("use_rag") else "llm_summarization"


def check_node_success(node_name: str):
    """
    Returns a conditional edge function that routes to error_handler on FAILED,
    or to the next node on SUCCESS.
    """
    status_key = f"{node_name}_status"

    def _check(state: PipelineState) -> str:
        if state.get(status_key) == "FAILED":
            return "error_handler"
        return "next"

    return _check


def should_retry_or_queue(state: PipelineState) -> str:
    """
    After error_handler: if retries remain, re-route to the failed node.
    If exhausted, go to finalize to write the error state.
    """
    if state.get("retry_count", 0) < state.get("retry_threshold", 3):
        return state.get("failed_node", "finalize")
    return "finalize"


def build_graph() -> StateGraph:
    """Build and compile the full pipeline graph."""
    graph = StateGraph(PipelineState)

    # Register nodes
    graph.add_node("load_patient_config", load_patient_config_node)
    graph.add_node("data_structuring", data_structuring_node)
    graph.add_node("run_lab_analysis", lab_analysis_node)
    graph.add_node("rag_retrieval", rag_retrieval_node)
    graph.add_node("llm_summarization", llm_summarization_node)
    graph.add_node("finalize", finalize_node)
    graph.add_node("error_handler", error_handler_node)

    # Entry
    graph.set_entry_point("load_patient_config")

    # Edges
    graph.add_edge("load_patient_config", "data_structuring")

    graph.add_conditional_edges(
        "data_structuring",
        check_node_success("data_structuring"),
        {"next": "run_lab_analysis", "error_handler": "error_handler"},
    )

    graph.add_conditional_edges(
        "run_lab_analysis",
        check_node_success("run_lab_analysis"),
        {"next": "rag_check", "error_handler": "error_handler"},
    )

    # RAG branch — use a pass-through conditional edge
    graph.add_node("rag_check", lambda state: {})
    graph.add_conditional_edges(
        "rag_check",
        should_run_rag,
        {"rag_retrieval": "rag_retrieval", "llm_summarization": "llm_summarization"},
    )

    graph.add_edge("rag_retrieval", "llm_summarization")

    graph.add_conditional_edges(
        "llm_summarization",
        check_node_success("llm_summarization"),
        {"next": "finalize", "error_handler": "error_handler"},
    )

    # Retry or queue
    graph.add_conditional_edges(
        "error_handler",
        should_retry_or_queue,
        {
            "data_structuring": "data_structuring",
            "run_lab_analysis": "run_lab_analysis",
            "llm_summarization": "llm_summarization",
            "finalize": "finalize",
        },
    )

    graph.add_edge("finalize", END)

    return graph.compile()
