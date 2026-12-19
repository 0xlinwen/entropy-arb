# 环境事实

> 这个代码仓库的运行环境。执行者靠它知道怎么构建、测试、启动；不知道的写“待补充”，不要猜。

| 项 | 值 |
| --- | --- |
| 平台 | macOS（本机直跑，Python 由 pyenv 提供） |
| 语言与版本 | Python 3.11.11（实测 `.venv/bin/python -V`）；PATH 上的 `python3` 是 3.9.6，建 venv 用 `/Users/mac/.pyenv/versions/3.11.11/bin/python3.11` |
| 依赖安装 | `/Users/mac/.pyenv/versions/3.11.11/bin/python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest`（`.venv/` 已被 `.gitignore` 忽略；实盘另加 `requirements-live.txt`） |
| 测试 | `.venv/bin/python -m pytest -q tests`：本机 Python 3.11.11 + rich 15.0.0，`TERM=dumb` 时 28 通过 / 1 失败，失败 `tests/test_dashboard.py::test_renders_key_numbers`，断言 `'sell_entropy' missing from render`（交易表 direction 列被截成 `sell_e…`）；原因：测试只给 `Console(width=120, force_terminal=True)`、不给 height，rich 15.0.0 在 `TERM=dumb` 下先返回 80×25、忽略 width（`Console.size` 里 `is_dumb_terminal` 提前返回）。同一环境 `TERM=xterm-256color`（或未设置 TERM）时 29/29 全过；云端 Python 3.13.18 + rich 15.0.0 也 29/29 全过（审查报告）。 |
| 静态检查 | `.venv/bin/ruff check . && .venv/bin/mypy entropy_arb main.py tools`；配置在 `pyproject.toml`，改到的文件存量问题连带修 |
| 启动 | 先 `cp config.example.yaml config.yaml`（策略配置，非密钥；缺 `thresholds` 会启动报错）<br>采集：`.venv/bin/python main.py --record-only --symbol SNDK --hedge lighter-rh`（无需密钥）<br>分析：`.venv/bin/python tools/analyze.py`（默认读 `logs/minutes.csv`）<br>实盘：`.venv/bin/python main.py --symbol SNDK --hedge lighter-rh`（**真金白银**，需先填 `.env`；不加 `--record-only` 就会真实下单） |

## 约定

- 任务状态的写入口：`devstack` CLI / MCP（以云端 `devstack server` 为准）；生成物不手改。
- `config.yaml` 与 `.env` 是本机文件，不进仓库；样例见 `config.example.yaml`、`.env.example`。
- 运行产物写在 `logs/`（`minutes.csv`、`engine.log`），已被忽略。
