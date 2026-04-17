"""
utils/exceptions.py — Custom exception classes for the pipeline.
"""


class PipelineError(Exception):
    """Base exception for all pipeline errors."""

    def __init__(self, message: str, node: str = "unknown"):
        self.node = node
        super().__init__(message)


class DataStructuringError(PipelineError):
    """Raised when the data_structuring node fails."""

    def __init__(self, message: str):
        super().__init__(message, node="data_structuring")


class LabAnalysisError(PipelineError):
    """Raised when the run_lab_analysis node fails."""

    def __init__(self, message: str):
        super().__init__(message, node="run_lab_analysis")


class LLMSummarizationError(PipelineError):
    """Raised when the llm_summarization node fails."""

    def __init__(self, message: str):
        super().__init__(message, node="llm_summarization")


class FinalizeError(PipelineError):
    """Raised when the finalize node fails."""

    def __init__(self, message: str):
        super().__init__(message, node="finalize")


class LLMCallError(Exception):
    """Raised when an LLM API call fails after retries."""

    pass
