"""ISO 文档解析流水线

公共 API：
    parse_document(file_path, file_data) -> (markdown, chunks)
    ParseError / ParserNotAvailable
"""
from app.services.parser.pipeline import (
    ParseError,
    ParserNotAvailable,
    parse_document,
)

__all__ = ["parse_document", "ParseError", "ParserNotAvailable"]
