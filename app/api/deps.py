"""FastAPI 依赖注入"""
from fastapi import Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.auth import get_current_user, require_admin  # noqa: F401
from app.services.config_store import ConfigStore
from app.services.embedding import EmbeddingService
from app.services.llm import LLMService
from app.services.retrieval import RetrievalService
from app.services.storage import StorageService
from app.services.vector_store import VectorStore


def get_storage() -> StorageService:
    return StorageService()


def get_embedding_service(db: Session = Depends(get_db)) -> EmbeddingService:
    return EmbeddingService(settings=ConfigStore(db).get_settings())


def get_vector_store(db: Session = Depends(get_db)) -> VectorStore:
    return VectorStore(db, settings=ConfigStore(db).get_settings())


def get_llm_service(db: Session = Depends(get_db)) -> LLMService:
    return LLMService(settings=ConfigStore(db).get_settings())


def get_retrieval_service(db: Session = Depends(get_db)) -> RetrievalService:
    return RetrievalService(db, settings=ConfigStore(db).get_settings())


def get_config_store(db: Session = Depends(get_db)) -> ConfigStore:
    return ConfigStore(db)
