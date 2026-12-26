# 澜序 Lantrace · Comet-Life

**跨文档检索与证据核验工作台**　[运行示例](#运行示例) · [检索流程](#检索流程) · [实验记录](#实验记录) · [本地部署](#本地部署)

一份材料写着项目所用的框架，另一份记录维护团队，第三份才有修复编号。澜序沿着这些标识查找原文，给出能回溯到来源的短答案。缺少关键关联或有效记录相互冲突时，系统会拒答。

![知识库中的证据核验示例，点击查看原文可以核对每一跳](docs/search.png)

## 运行示例

在仓库根目录执行以下命令。需要 Python 3.12 和 [uv](https://docs.astral.sh/uv/)。首次安装依赖需要联网，之后可以在没有模型、数据库和 API 密钥的情况下运行。

```bash
cd api
uv sync --frozen
uv run --frozen python demo.py
uv run --frozen pytest -q
```

[示例](api/demo.py)直接调用核验函数。问题是“《晨光》故障修复编号是什么？”。

| 输入资料 | 预期结果 | 原因 |
| --- | --- | --- |
| 晨光采用 TB119，TB119 由 NM220 维护，NM220 的修复编号是 FK771 | `FK771` | 三份材料之间的标识可连通 |
| 移除团队交接记录 | 拒答 | 无法确认工单属于这个项目 |
| 追加另一份给出不同编号的有效工单 | 拒答 | 证据冲突，无法唯一确定 |

## 检索流程

```mermaid
flowchart LR
    A[问题与用户范围] --> B[召回候选片段]
    B --> C[补查缺失关联]
    C --> D[核对主体、时点与版本]
    D --> E{证据充分且一致}
    E -->|是| F[返回答案和引用]
    E -->|否| G[拒答或请求补证]
```

| 想看什么 | 代码入口 |
| --- | --- |
| 用关键词与向量召回候选，融合排名，精排失败后回退 | [local_search.py](api/app/core/rag/local_search.py) |
| 识别问题缺少的关联，补查对应证据 | [proof.py](api/app/core/rag/proof.py) · [repair_search.py](api/app/core/rag/repair_search.py) |
| 核对编号、时间、版本及同源约束 | [verified_fields.py](api/app/core/rag/verified_fields.py) · [verified_runtime.py](api/app/core/rag/verified_runtime.py) |
| 在聊天中复核本轮有权访问的引用 | [grounded.py](api/app/core/agent/grounded.py) |
| 切换检索模式，展开命中的原文片段 | [搜索接口](api/app/controllers/search_controller.py) · [搜索页](web/src/pages/SearchPage.tsx) |

`GET /api/search` 需要登录。默认模式为 `auto`。选择 `verify` 可以核验字段，`verify_versions` 用于多份版本相互竞争的情况。带 `_rsi` 后缀的权重方案保留为对照选项。

## 实验记录

本地中文合成留出集的严格判定同时考查答案、支持片段覆盖和必要时的拒答。表格给出通过的题数与总题数。

| 方案 | 常规题 | 版本竞争题 |
| --- | ---: | ---: |
| 仅用旧版分型策略 | 120 / 192 | 73 / 160 |
| 去除证据扩展 | 128 / 192 | 85 / 160 |
| 预选人工策略 | 191 / 192 | 145 / 160 |
| 学习权重策略 | 191 / 192 | 145 / 160 |

在这两组题上，补查证据带来的变化比调权更明显。学习权重与人工策略打平，因此保留手工选择。合成题复用了部分模板，结果仅用于同一实验内的比较。仓库保留了[回归测试](api/tests/test_verified_fields.py)，未附完整评测语料与运行日志。

## 本地部署

从仓库根目录启动 Docker Compose。需要 Python 3 和运行中的 Docker，首次构建会下载镜像、IK 分词插件、Python 依赖与分词词表。

```bash
python init_env.py
docker compose up --build -d
docker compose ps
```

1. 打开 [澜序工作台](http://127.0.0.1:5188/life)，注册本地账号。可在 [健康检查](http://127.0.0.1:18021/api/health) 查看各服务状态。
2. 在知识库上传几份测试资料。解析完成后，从全局搜索切换到「证据核验」并展开匹配的原文。
3. 使用模型问答时，在模型配置页添加自己的服务。默认部署不提供模型权重与 API 密钥。离线向量和精排还需另配 ONNX Runtime、NumPy、分词器及[匹配的模型目录](api/app/core/rag/lan_models.py)。

[部署配置](compose.yaml)将 React 前端与 FastAPI 后端绑定到本机。PostgreSQL 存放业务记录，Elasticsearch 负责检索，Neo4j 保存记忆关系，Redis 和 Celery 处理后台任务。上传文件保存在独立卷中。

`python init_env.py` 只在缺少 `.env` 时生成本地配置。请保留其中的加密密钥。使用 `docker compose down` 停止服务并保留数据卷。

## 项目来源

基于 [lm041520/Comet](https://github.com/lm041520/Comet) 扩展。此分支聚焦中文检索、跨文档核验、时序与版本判断，以及对应的工作台交互。
