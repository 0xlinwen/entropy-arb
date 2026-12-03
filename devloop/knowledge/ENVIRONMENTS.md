# 环境事实

> 这个代码仓库的运行环境。执行者靠它知道怎么构建、测试、启动；不知道的留空，不要猜。

| 项 | 值 |
| --- | --- |
| 平台 | macOS（本机直跑，Python 由 pyenv 提供） |
| 语言与版本 | Python 3.11（实测 3.11.11；系统自带的 3.9 下 `asyncio` 相关测试会失败，不要用） |
| 依赖安装 | `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest`（`.venv/` 已被 `.gitignore` 忽略；实盘另加 `requirements-live.txt`） |
| 测试 | `.venv/bin/python -m pytest -q tests`（基线实测：28 通过 / 1 失败，失败的是 `tests/test_dashboard.py::test_renders_key_numbers`，与本机环境无关） |
| 启动 | 采集：`.venv/bin/python main.py --record-only --symbol SNDK --hedge lighter-rh`（无需密钥）<br>分析：`.venv/bin/python tools/analyze.py`<br>实盘：`.venv/bin/python main.py --symbol SNDK --hedge lighter-rh`（**真金白银**，需先填 `.env`，不加 `--record-only` 就会真实下单） |

## 约定

- 任务状态的写入口：`devloop/bin/devctl`；生成物不手改。
- `config.yaml` 与 `.env` 是本机文件，不进仓库；样例见 `config.example.yaml`、`.env.example`。
- 运行产物写在 `logs/`（`minutes.csv`、`engine.log`），已被忽略。
