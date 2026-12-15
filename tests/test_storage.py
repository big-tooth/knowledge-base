"""存储服务测试（mock Minio 客户端，不连外部服务）"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from minio.error import S3Error

import app.services.storage as storage_mod


def _fake_settings():
    return SimpleNamespace(
        storage_backend="minio",
        minio_bucket="iso-documents",
        minio_endpoint="localhost:9000",
        minio_access_key="key",
        minio_secret_key="secret",
        minio_secure=False,
    )


def _make_service(monkeypatch, client):
    monkeypatch.setattr(storage_mod, "Minio", lambda **kwargs: client)
    monkeypatch.setattr(storage_mod, "get_settings", _fake_settings)
    return storage_mod.StorageService()


def test_upload_creates_bucket_when_missing(monkeypatch):
    """桶不存在时上传自动建桶（NoSuchBucket 场景）"""
    client = MagicMock()
    client.bucket_exists.return_value = False
    svc = _make_service(monkeypatch, client)

    path = svc.upload_file(b"%PDF-1.4", "test.pdf")

    client.make_bucket.assert_called_once_with(bucket_name="iso-documents")
    client.put_object.assert_called_once()
    assert path.startswith("documents/")
    assert path.endswith(".pdf")


def test_upload_reuses_existing_bucket(monkeypatch):
    """桶已存在时不重复建桶"""
    client = MagicMock()
    client.bucket_exists.return_value = True
    svc = _make_service(monkeypatch, client)

    svc.upload_file(b"%PDF-1.4", "test.pdf")
    svc.upload_file(b"%PDF-1.4", "test2.pdf")

    client.make_bucket.assert_not_called()
    assert client.put_object.call_count == 2
    # 桶存在性只检查一次
    assert client.bucket_exists.call_count == 1


def test_upload_s3_error_not_degraded(monkeypatch):
    """S3 认证/权限错误直接抛出，不降级到本地"""
    client = MagicMock()
    client.bucket_exists.side_effect = S3Error(
        None, "InvalidAccessKeyId", "bad key", None, None, None
    )
    svc = _make_service(monkeypatch, client)

    with pytest.raises(S3Error):
        svc.upload_file(b"%PDF-1.4", "test.pdf")


def test_upload_degrades_to_local_on_connection_error(monkeypatch, tmp_path):
    """连接异常时降级本地目录写入"""
    client = MagicMock()
    client.bucket_exists.side_effect = ConnectionError("refused")
    svc = _make_service(monkeypatch, client)
    monkeypatch.chdir(tmp_path)

    path = svc.upload_file(b"%PDF-1.4", "test.pdf")

    saved = tmp_path / "uploads" / path
    assert saved.read_bytes() == b"%PDF-1.4"
    client.put_object.assert_not_called()


def test_delete_prefix_local(monkeypatch, tmp_path):
    """本地模式按前缀删除目录及文件"""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "uploads" / "parsed" / "2" / "images").mkdir(parents=True)
    (tmp_path / "uploads" / "parsed" / "2" / "images" / "a.jpg").write_bytes(b"x")
    (tmp_path / "uploads" / "parsed" / "2" / "images" / "b.png").write_bytes(b"y")
    client = MagicMock()
    svc = _make_service(monkeypatch, client)
    monkeypatch.setattr(svc, "_local_mode", True)

    count = svc.delete_prefix("parsed/2/images/")

    assert count == 2
    assert not (tmp_path / "uploads" / "parsed" / "2" / "images").exists()


def test_delete_prefix_remote(monkeypatch):
    """远端模式按前缀列举并删除对象"""
    client = MagicMock()
    client.list_objects.return_value = [
        MagicMock(object_name="parsed/2/images/a.jpg"),
        MagicMock(object_name="parsed/2/images/b.png"),
    ]
    svc = _make_service(monkeypatch, client)

    count = svc.delete_prefix("parsed/2/images/")

    assert count == 2
    assert client.remove_object.call_count == 2
