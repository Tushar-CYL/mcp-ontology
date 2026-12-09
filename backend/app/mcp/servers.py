"""Four FastMCP servers. HTTP calls and in-process calls share these functions."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from backend.app.mcp import context_tools, kg_tools, ontology_tools, semantic_tools

ONTOLOGY = {
    "resolve_concept": ontology_tools.resolve_concept,
    "resolve_question": ontology_tools.resolve_question,
    "list_concepts": ontology_tools.list_concepts,
    "expand_synonym": ontology_tools.expand_synonym,
    "get_class_hierarchy": ontology_tools.get_class_hierarchy,
    "validate_constraint": ontology_tools.validate_constraint,
    "list_measures_for_concept": ontology_tools.list_measures_for_concept,
}
KG = {
    "find_entity": kg_tools.find_entity,
    "get_neighbors": kg_tools.get_neighbors,
    "shortest_path": kg_tools.shortest_path,
    "graph_rag_search": kg_tools.graph_rag_search,
    "resolve_entity_across_sources": kg_tools.resolve_entity_across_sources,
}
SEMANTIC = {
    "get_metric": semantic_tools.get_metric,
    "list_dimensions": semantic_tools.list_dimensions,
    "compile_metric_to_sql": semantic_tools.compile_metric_to_sql,
    "check_grain": semantic_tools.check_grain,
    "explain_variance": semantic_tools.explain_variance,
    "resolve_business_term": semantic_tools.resolve_business_term,
    "find_metric": semantic_tools.find_metric,
    "semantic_search": semantic_tools.semantic_search,
}
CONTEXT = {
    "get_user_scope": context_tools.get_user_scope,
    "ask_context": context_tools.ask_context,
    "get_session_memory": context_tools.get_session_memory,
    "get_report_history": context_tools.get_report_history,
    "get_preferred_grain": context_tools.get_preferred_grain,
    "check_entitlement": context_tools.check_entitlement,
}

SERVERS = {
    "ontology": ONTOLOGY,
    "kg": KG,
    "semantic": SEMANTIC,
    "context": CONTEXT,
}


def call_tool(server: str, name: str, arguments: dict | None) -> dict:
    tools = SERVERS.get(server)
    if tools is None:
        return {"ok": False, "data": None, "error": f"unknown server {server}"}
    fn = tools.get(name)
    if fn is None:
        return {"ok": False, "data": None, "error": f"unknown tool {name}"}
    try:
        return fn(**(arguments or {}))
    except TypeError as exc:
        return {"ok": False, "data": None, "error": str(exc)}


def build_fastmcp(name: str, tools: dict) -> FastMCP:
    mcp = FastMCP(name)

    def _bind(tool_name, fn):
        def runner(**kwargs):
            return fn(**kwargs)
        runner.__name__ = tool_name
        return mcp.tool()(runner)

    for tool_name, fn in tools.items():
        _bind(tool_name, fn)
    return mcp


def fastmcp_apps() -> dict[str, object]:
    return {name: build_fastmcp(name, tools).sse_app() for name, tools in SERVERS.items()}
