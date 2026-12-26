# 澜序 API

[返回项目说明](../README.md) · [检索入口](app/controllers/search_controller.py) · [证据核验](app/core/rag/verified_runtime.py) · [测试用例](tests)

在当前目录使用 Python 3.12 和 uv。

```bash
uv sync --frozen
uv run --frozen python demo.py
uv run --frozen pytest -q
```

示例和单元测试不需要外部模型。完整服务使用上级目录的 [Compose 配置](../compose.yaml)，API 启动时会执行 Alembic 迁移。开发时请使用独立数据库。
