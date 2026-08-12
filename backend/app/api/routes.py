from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.agent.graph import get_agent
from app.rag.ingest import KB_DIR

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


class KbDocSummary(BaseModel):
    slug: str
    title: str


class KbDoc(KbDocSummary):
    content: str


def _doc_title(path) -> str:
    first_line = path.read_text(encoding="utf-8").splitlines()[0]
    return first_line.lstrip("#").strip() if first_line.startswith("#") else path.stem


@router.get("/kb/docs", response_model=list[KbDocSummary])
def list_kb_docs():
    return [KbDocSummary(slug=p.stem, title=_doc_title(p)) for p in sorted(KB_DIR.glob("*.md"))]


@router.get("/kb/docs/{slug}", response_model=KbDoc)
def get_kb_doc(slug: str):
    path = (KB_DIR / f"{slug}.md").resolve()
    if path.parent != KB_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="doc not found")
    return KbDoc(slug=slug, title=_doc_title(path), content=path.read_text(encoding="utf-8"))


class ChatRequest(BaseModel):
    query: str


class ChatResponse(BaseModel):
    route: str
    response: str


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    agent = get_agent()
    result = agent.invoke({"query": request.query})
    return ChatResponse(route=result["route"], response=result["response"])
