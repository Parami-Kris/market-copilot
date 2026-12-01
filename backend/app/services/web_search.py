"""SerpApi web-search fallback for queries outside the KB's scope."""

import requests

from app.config import get_settings

SEARCH_URL = "https://serpapi.com/search"


def search_web(query: str, num_results: int = 5) -> list[dict]:
    settings = get_settings()
    response = requests.get(
        SEARCH_URL,
        params={
            "q": query,
            "engine": "google",
            "num": num_results,
            "api_key": settings.serp_api_key,
        },
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()

    results = []
    for item in data.get("organic_results", [])[:num_results]:
        results.append(
            {
                "title": item.get("title", ""),
                "snippet": item.get("snippet", ""),
                "link": item.get("link", ""),
            }
        )
    return results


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
