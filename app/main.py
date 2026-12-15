"""FastAPI 应用入口"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import documents, health, query, auth, admin, cards, settings, compare
from app.database import init_db, SessionLocal

app = FastAPI(title="通用知识库")

# CORS 允许所有来源
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 挂载 API 路由
app.include_router(documents.router)
app.include_router(query.router)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(cards.router)
app.include_router(settings.router)
app.include_router(compare.router)

# 挂载静态文件（必须在 API 路由之后）
app.mount("/", StaticFiles(directory="web", html=True), name="static")


@app.on_event("startup")
def on_startup():
    init_db()
    from app.services.config_store import init_defaults
    db = SessionLocal()
    try:
        init_defaults(db)
        db.commit()
    finally:
        db.close()
