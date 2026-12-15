"""MinerU 解析器封装：优先远程 API，其次本地 SDK/CLI，均不可用时抛 ParserNotAvailable"""
import logging
import os
import shutil
import tempfile
from pathlib import Path

from app.config import Settings, get_settings
from app.services.parser.pipeline import ParserNotAvailable

logger = logging.getLogger(__name__)

# 模块级检测 MinerU 可用性
try:
    import mineru  # type: ignore[import-untyped]  # noqa: F401

    MINERU_AVAILABLE = True
except ImportError:
    MINERU_AVAILABLE = False
    logger.debug("mineru 未安装，MinerU 解析器不可用")


def parse_with_mineru(
    file_path: str,
    file_data: bytes,
    settings: Settings | None = None,
    timeout: int = 300,
) -> tuple[str, dict[str, bytes]]:
    """使用 MinerU 解析文档，返回 (Markdown 文本, {图片名: 图片字节})。

    配置了 mineru_api_base 时走远程 API（SaaS/自部署均可）；
    否则尝试本地 SDK/CLI。接口不兼容或调用失败时抛出 ParserNotAvailable 让上层降级。
    """
    settings = settings or get_settings()

    # 1. 远程 MinerU API（推荐，无需本地部署模型）
    if settings.mineru_api_base:
        try:
            from app.services.mineru_api import MinerUApiService

            return MinerUApiService(settings=settings).parse_pdf(
                Path(file_path).name or "document.pdf", file_data
            )
        except Exception as exc:
            raise ParserNotAvailable(f"MinerU API 解析失败: {exc}") from exc

    # 2. 本地 SDK/CLI 回退
    if not MINERU_AVAILABLE:
        raise ParserNotAvailable(
            "mineru 包未安装且未配置 mineru_api_base（MinerU API 地址）"
        )

    try:
        return _do_parse(file_path, file_data)
    except ParserNotAvailable:
        raise
    except Exception as exc:
        raise ParserNotAvailable(f"MinerU 解析失败: {exc}") from exc


# ---------------------------------------------------------------------------
# 内部实现
# ---------------------------------------------------------------------------

def _do_parse(file_path: str, file_data: bytes) -> tuple[str, dict[str, bytes]]:
    """尝试已知的 MinerU API 入口，返回 (Markdown, 图片字典)。"""
    # 尝试 SDK API: mineru.parser.parse
    try:
        from mineru.parser import parse as mineru_parse  # type: ignore[import-untyped]

        return _parse_via_sdk(mineru_parse, file_data)
    except (ImportError, AttributeError):
        pass

    # 尝试 CLI API: mineru.cli.common.do_parse
    try:
        from mineru.cli.common import do_parse  # type: ignore[import-untyped]

        return _parse_via_cli(do_parse, file_path, file_data)
    except (ImportError, AttributeError):
        pass

    raise ParserNotAvailable("找不到兼容的 MinerU API（mineru.parser.parse / mineru.cli.common.do_parse）")


def _parse_via_sdk(parse_fn, file_data: bytes) -> tuple[str, dict[str, bytes]]:
    """通过 mineru.parser.parse SDK API 解析。"""
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".pdf", prefix="mineru_input_")
    try:
        os.write(tmp_fd, file_data)
        os.close(tmp_fd)
        result = parse_fn(tmp_path)
        return result.markdown(), {}
    finally:
        try:
            os.close(tmp_fd)
        except OSError:
            pass
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def _parse_via_cli(do_parse_fn, file_path: str, file_data: bytes) -> tuple[str, dict[str, bytes]]:
    """通过 mineru.cli.common.do_parse CLI API 解析（结果写入临时目录）。"""
    output_dir = tempfile.mkdtemp(prefix="mineru_out_")
    try:
        stem = Path(file_path).stem or "document"
        do_parse_fn(
            output_dir=output_dir,
            pdf_file_names=[stem],
            pdf_bytes_list=[file_data],
            p_lang_list=["en"],
        )
        markdown = _read_output_markdown(output_dir, stem)
        return markdown, _collect_output_images(output_dir)
    finally:
        shutil.rmtree(output_dir, ignore_errors=True)


def _read_output_markdown(output_dir: str, stem: str) -> str:
    """从 MinerU 输出目录中读取 Markdown 文件。"""
    root = Path(output_dir)

    # 常见输出路径
    for candidate in (root / stem / f"{stem}.md", root / f"{stem}.md"):
        if candidate.exists():
            return candidate.read_text(encoding="utf-8")

    # 递归搜索
    md_files = sorted(root.rglob("*.md"))
    if md_files:
        return md_files[0].read_text(encoding="utf-8")

    raise ParserNotAvailable("MinerU 未生成 Markdown 输出")


def _collect_output_images(output_dir: str) -> dict[str, bytes]:
    """收集输出目录中 images/ 下的图片（best-effort）"""
    images: dict[str, bytes] = {}
    for path in Path(output_dir).rglob("*"):
        if path.is_file() and "images" in path.parts[:-1]:
            images[path.name] = path.read_bytes()
    return images
