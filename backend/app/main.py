from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.middleware import HardeningMiddleware, configure_logging

settings = get_settings()
configure_logging()
_docs = settings.docs_enabled and settings.app_env != "production"
app = FastAPI(title=settings.app_name, version="0.1.0",
              docs_url="/docs" if _docs else None, redoc_url=None,
              openapi_url="/openapi.json" if _docs else None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-Id", "Idempotency-Key"],
)
app.add_middleware(HardeningMiddleware)  # added last = outermost: limits and headers apply to CORS responses too
app.include_router(api_router, prefix=settings.api_v1_prefix)
