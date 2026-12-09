"""Enterprise multi-layer chatbot (Ontology · KG · Semantic · Context).

Uses LangGraph for orchestration, DuckDB for memory, SQLGlot for SQL
validation, and the project's EYQClient for the LLM.
"""

from chatbot.agent import answer

__all__ = ["answer"]
