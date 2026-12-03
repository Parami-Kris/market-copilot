import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import get_settings
from app.ml.inference import refresh_features_table
from app.services import quotes

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm the risk model's price data in the background so the first risk
    # question doesn't wait on ~50 downloads.
    threading.Thread(target=refresh_features_table, daemon=True).start()
    # First movers load pulls 50 daily histories from Firstock (~15 s); do it now.
    threading.Thread(target=quotes.warm, daemon=True).start()
    yield


app = FastAPI(title="Market Copilot", lifespan=lifespan)

# Vite's default dev port plus any deployed origins from CORS_ORIGINS.
# Explicit allowlist (not "*").
_extra_origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", *_extra_origins],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
