from functools import lru_cache

from langgraph.graph import END, StateGraph

from app.agent.nodes import (
    chat,
    document,
    kb_search,
    market_data,
    research,
    respond,
    risk_model,
    router,
    web_search,
)
from app.agent.state import AgentState


def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("router", router)
    graph.add_node("kb_search", kb_search)
    graph.add_node("web_search", web_search)
    graph.add_node("risk_model", risk_model)
    graph.add_node("market_data", market_data)
    graph.add_node("research", research)
    graph.add_node("document", document)
    graph.add_node("chat", chat)
    graph.add_node("respond", respond)

    graph.set_entry_point("router")
    graph.add_conditional_edges(
        "router",
        lambda state: state["route"],
        {
            "kb": "kb_search",
            "risk": "risk_model",
            "market": "market_data",
            "research": "research",
            "document": "document",
            "chat": "chat",
        },
    )
    # web_search is only ever reached as a kb_search escalation, not a
    # top-level router destination — the router doesn't (and shouldn't) try
    # to guess "web" directly; kb_search's own retrieval confidence decides.
    graph.add_conditional_edges(
        "kb_search",
        lambda state: "web_search" if not state.get("kb_in_scope") else "respond",
        {"web_search": "web_search", "respond": "respond"},
    )
    # A company with no market data (unlisted, like NSE Ltd, or a symbol the
    # data source lacks) still gets an answer: knowledge base, then web.
    for node, key in (("research", "research_output"), ("market_data", "market_data")):
        graph.add_conditional_edges(
            node,
            lambda state, key=key: "kb_search" if (state.get(key) or {}).get("error") else "respond",
            {"kb_search": "kb_search", "respond": "respond"},
        )
    for node in ("web_search", "risk_model", "document", "chat"):
        graph.add_edge(node, "respond")
    graph.add_edge("respond", END)

    return graph.compile()


@lru_cache
def get_agent():
    return build_graph()
