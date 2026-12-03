"""SerpApi web-search fallback for queries outside the KB's scope."""

import requests

from app.config import get_settings

SEARCH_URL = "https://serpapi.com/search"


def search_web(query: str, num_results: int = 8) -> list[dict]:
    settings = get_settings()
    response = requests.get(
        SEARCH_URL,
        params={
            "q": query,
            "engine": "google",
            "gl": "in",
            "num": num_results,
            "api_key": settings.serp_api_key,
        },
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()

    results = []
    # Google's own summary boxes, when present, are the densest facts on the page.
    box = data.get("answer_box") or {}
    box_text = box.get("snippet") or box.get("answer") or " ".join(box.get("list", [])[:5])
    if box_text:
        results.append({"title": box.get("title", "Google answer"), "snippet": box_text, "link": box.get("link", "")})
    graph = data.get("knowledge_graph") or {}
    if graph.get("description"):
        results.append(
            {"title": graph.get("title", "Overview"), "snippet": graph["description"], "link": graph.get("source", {}).get("link", "")}
        )
    for item in data.get("organic_results", [])[:num_results]:
        snippet = item.get("snippet", "")
        extra = item.get("rich_snippet", {}).get("top", {}).get("extensions") or []
        if extra:
            snippet += " (" + ", ".join(str(e) for e in extra[:4]) + ")"
        results.append(
            {"title": item.get("title", ""), "snippet": snippet, "link": item.get("link", ""), "date": item.get("date")}
        )
    return [r for r in results if r["snippet"]]


def search_news(query: str, num_results: int = 5) -> list[dict]:
    """Recent news (Google News via SerpApi), newest window first: past day,
    then past week. "Why did X move today" needs reporting, not quote pages."""
    settings = get_settings()
    for window in ("qdr:d", "qdr:w"):
        response = requests.get(
            SEARCH_URL,
            params={
                "q": query,
                "engine": "google",
                "tbm": "nws",
                "tbs": window,
                "num": num_results,
                "api_key": settings.serp_api_key,
            },
            timeout=10,
        )
        response.raise_for_status()
        items = response.json().get("news_results", [])[:num_results]
        if items:
            return [
                {
                    "title": item.get("title", ""),
                    "snippet": " · ".join(p for p in (item.get("source"), item.get("date"), item.get("snippet")) if p),
                    "link": item.get("link", ""),
                }
                for item in items
            ]
    return search_web(query, num_results)
