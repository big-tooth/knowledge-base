"""文件存储服务 — MinIO 优先, 不可用时降级到本地 ./uploads/ 目录"""
import logging
import shutil
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path

from minio import Minio
from minio.error import S3Error

from app.config import get_settings

logger = logging.getLogger(__name__)

# MinIO 不可用时的本地降级存储根目录 (相对项目工作目录)
LOCAL_ROOT = Path("uploads")


class StorageService:
    """对象存储服务: MinIO 正常时走对象存储, 连接失败降级为本地文件系统"""

    def __init__(self):
        settings = get_settings()
        self._local_mode = settings.storage_backend == "local"
        self._bucket_ready = False
        if self._local_mode:
            logger.info("使用本地文件存储(./%s/)", LOCAL_ROOT)
            return
        self.bucket = settings.minio_bucket
        self.client = Minio(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    # ---------- 内部 ----------

    def _degrade(self, exc: Exception) -> None:
        """记录 warning 并切换到本地存储模式"""
        logger.warning("MinIO 不可用, 降级为本地文件存储(./%s/): %s", LOCAL_ROOT, exc)
        self._local_mode = True

    def _local_path(self, file_path: str) -> Path:
        return LOCAL_ROOT / file_path

    def _ensure_bucket_ready(self) -> None:
        """确保远端存储桶存在（每实例只检查一次），失败策略同 ensure_bucket"""
        if self._bucket_ready:
            return
        self.ensure_bucket()
        if not self._local_mode:
            self._bucket_ready = True

    # ---------- 公开 API ----------

    def ensure_bucket(self) -> None:
        """确保存储桶存在 (本地模式下确保存储目录存在)"""
        if not self._local_mode:
            try:
                if not self.client.bucket_exists(bucket_name=self.bucket):
                    self.client.make_bucket(bucket_name=self.bucket)
                return
            except S3Error:
                raise  # 服务可达但请求被拒, 属于配置/权限问题, 不降级
            except Exception as exc:
                self._degrade(exc)
        LOCAL_ROOT.mkdir(parents=True, exist_ok=True)

    def upload_file(
        self, file_data: bytes, filename: str, object_name: str | None = None
    ) -> str:
        """上传文件, 返回存储路径 (如 documents/2024/xxx.pdf)。

        object_name 指定时使用固定路径（如 parsed/{doc_id}/images/{name}）。
        """
        if object_name is None:
            suffix = Path(filename).suffix
            object_name = f"documents/{datetime.now().year}/{uuid.uuid4().hex}{suffix}"
        if not self._local_mode:
            try:
                self._ensure_bucket_ready()
                if not self._local_mode:
                    self.client.put_object(
                        bucket_name=self.bucket,
                        object_name=object_name,
                        data=BytesIO(file_data),
                        length=len(file_data),
                    )
                    return object_name
            except S3Error:
                raise
            except Exception as exc:
                self._degrade(exc)
        path = self._local_path(object_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(file_data)
        return object_name

    def download_file(self, file_path: str) -> bytes:
        """下载文件内容"""
        if not self._local_mode:
            try:
                response = self.client.get_object(
                    bucket_name=self.bucket, object_name=file_path
                )
                try:
                    return response.read()
                finally:
                    response.close()
                    response.release_conn()
            except S3Error:
                raise
            except Exception as exc:
                self._degrade(exc)
        return self._local_path(file_path).read_bytes()

    def delete_file(self, file_path: str) -> None:
        """删除文件"""
        if not self._local_mode:
            try:
                self.client.remove_object(bucket_name=self.bucket, object_name=file_path)
                return
            except S3Error:
                raise
            except Exception as exc:
                self._degrade(exc)
        self._local_path(file_path).unlink(missing_ok=True)

    def delete_prefix(self, prefix: str) -> int:
        """删除指定前缀下的全部对象/文件（如 parsed/3/images/），返回删除数量"""
        if not self._local_mode:
            try:
                count = 0
                for obj in self.client.list_objects(self.bucket, prefix=prefix):
                    self.client.remove_object(self.bucket, obj.object_name)
                    count += 1
                return count
            except S3Error:
                raise
            except Exception as exc:
                self._degrade(exc)
        root = self._local_path(prefix)
        count = 0
        if root.is_dir():
            for item in root.rglob("*"):
                if item.is_file():
                    item.unlink(missing_ok=True)
                    count += 1
            shutil.rmtree(root, ignore_errors=True)
        elif root.exists():
            root.unlink(missing_ok=True)
            count = 1
        return count
