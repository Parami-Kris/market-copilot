from typing import Literal, TypedDict

Route = Literal["kb", "web", "risk", "market", "research"]


class AgentState(TypedDict, total=False):
    query: str
    route: Route
    kb_results: list[dict]
    kb_in_scope: bool
    kb_answer: str
    web_results: list[str]
    risk_output: dict
    market_data: dict
    research_output: dict
    response: str
