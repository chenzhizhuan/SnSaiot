"""容器内 Compose 注入的对象存储配置必须优先于源码 .env。

背景：run.py 以 override=True 加载 /app/.env，源码里残留的开发默认值
（MINIO_ENDPOINT=localhost:9000）会覆盖部署注入的端口映射（如 127.0.0.1:19900），
导致 AI 的对象下载代理连到错误的 S3 服务并报 InvalidAccessKeyId（数据集封面/模型图片 500）。
与 DATABASE_URL 的容器保护同理，这里为对象存储配置补上同样的优先级保护。
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.utils import ai_env


STORAGE_KEYS = (
    "MINIO_ENDPOINT",
    "MINIO_ACCESS_KEY",
    "MINIO_SECRET_KEY",
    "MINIO_SECURE",
    "S3_ENDPOINT",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
    "NACOS_SERVER",
)


class TestContainerStorageEnvPriority(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tempdir.name)
        self._saved = {key: os.environ.get(key) for key in STORAGE_KEYS}
        for key in STORAGE_KEYS:
            os.environ.pop(key, None)
        (self.root / ".env").write_text(
            "MINIO_ENDPOINT=localhost:9000\n"
            "MINIO_ACCESS_KEY=minioadmin\n"
            "MINIO_SECRET_KEY=source-secret\n"
            "MINIO_SECURE=false\n"
            "NACOS_SERVER=localhost:8848\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tempdir.cleanup()

    def _load(self, *, in_container: bool) -> None:
        with mock.patch.object(ai_env, "ai_root_dir", return_value=str(self.root)), \
                mock.patch.object(ai_env, "_running_in_container", return_value=in_container):
            ai_env.load_ai_env(override=True)

    def test_container_compose_storage_env_wins_over_source_env(self) -> None:
        os.environ["MINIO_ENDPOINT"] = "127.0.0.1:19900"
        os.environ["MINIO_ACCESS_KEY"] = "deploy-access-key"
        os.environ["MINIO_SECRET_KEY"] = "deploy-secret-key"
        os.environ["MINIO_SECURE"] = "false"

        self._load(in_container=True)

        self.assertEqual(os.environ["MINIO_ENDPOINT"], "127.0.0.1:19900")
        self.assertEqual(os.environ["MINIO_ACCESS_KEY"], "deploy-access-key")
        self.assertEqual(os.environ["MINIO_SECRET_KEY"], "deploy-secret-key")

    def test_container_s3_alias_env_also_protected(self) -> None:
        os.environ["S3_ENDPOINT"] = "127.0.0.1:19900"
        os.environ["S3_ACCESS_KEY"] = "deploy-access-key"
        os.environ["S3_SECRET_KEY"] = "deploy-secret-key"

        self._load(in_container=True)

        self.assertEqual(os.environ["S3_ENDPOINT"], "127.0.0.1:19900")
        self.assertEqual(os.environ["S3_ACCESS_KEY"], "deploy-access-key")
        self.assertEqual(os.environ["S3_SECRET_KEY"], "deploy-secret-key")

    def test_container_compose_nacos_server_wins_over_source_env(self) -> None:
        os.environ["NACOS_SERVER"] = "localhost:18848"

        self._load(in_container=True)

        self.assertEqual(os.environ["NACOS_SERVER"], "localhost:18848")

    def test_container_without_compose_value_falls_back_to_file(self) -> None:
        self._load(in_container=True)

        self.assertEqual(os.environ["MINIO_ENDPOINT"], "localhost:9000")
        self.assertEqual(os.environ["MINIO_ACCESS_KEY"], "minioadmin")

    def test_non_container_keeps_source_override_behavior(self) -> None:
        os.environ["MINIO_ENDPOINT"] = "127.0.0.1:19900"

        self._load(in_container=False)

        self.assertEqual(os.environ["MINIO_ENDPOINT"], "localhost:9000")


if __name__ == "__main__":
    unittest.main()
