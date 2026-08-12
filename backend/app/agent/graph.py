from functools import lru_cache

from langgraph.graph import END, StateGraph

from app.agent.nodes import (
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
    graph.add_node("respond", respond)

    graph.set_entry_point("router")
    graph.add_conditional_edges(
        "router",
        lambda state: state["route"],
        {
            "kb": "kb_search",
            "web": "web_search",
            "risk": "risk_model",
            "market": "market_data",
            "research": "research",
        },
    )
    for node in ("kb_search", "web_search", "risk_model", "market_data", "research"):
        graph.add_edge(node, "respond")
    graph.add_edge("respond", END)

    return graph.compile()


@lru_cache
def get_agent():
    return build_graph()
