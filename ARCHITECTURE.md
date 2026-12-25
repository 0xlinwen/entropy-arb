# 方向与架构 ARCHITECTURE

> 任务简报只给本文件的路径（派发方 / 讨论记忆包才带摘录）。它回答“要去哪、不去哪、哪些结构不能动”。
> 模块依赖树与调用链地图由程序从源码实时 AST 动态派生（用 `devstack arch map` / `devstack arch flow` 检索，不再维护静态 `architecture.json`；改动顶层目录分工或核心约束须同步本文件并通过 `devstack arch check --strict`）。
> 只有人或派发方能改（受保护路径）；执行者发现它与任务冲突时，停手并标记 blocked。
> 本文件与旧任务的交接、代码注释说法不一致时，**以本文件为准**：交接是当时的历史记录，这里是整理后的现行结论。
> 保持短（建议 ≤60 行）：写结论，不写过程。

## 目标

同一个永续品种在 Entropy 与另一个交易所之间出现可成交溢价时，同时吃单卖出贵的一边、买入便宜的一边，
持有 delta 中性仓位，等溢价回落到中枢后反向平仓。溢价中枢与上下带来自采集数据的实测，不靠猜。

## 不做什么

- 没有模拟盘：只有 `--record-only` 采集与实盘两种运行方式（README“There is no paper mode”）。
- 不做资金费套利：两所资金费未建模，靠仓位上限约束。
- 不在配置里选市场：`--symbol` 与 `--hedge` 每次启动显式给。
- 不把密钥放进配置文件：密钥只在 `.env`。

## 结构与边界

| 目录/模块 | 负责什么 | 可以依赖 | 不可以依赖 |
| --- | --- | --- | --- |
| `main.py` | 命令行入口：解析参数，装配配置与引擎 | config、engine | 交易所适配器内部实现 |
| `entropy_arb/config.py` | 读 YAML 与 `.env`，严格校验（未知键名报错） | PyYAML、python-dotenv | 引擎、网络 |
| `entropy_arb/book.py` | 订单簿与含手续费的套利规模计算 | 标准库 | 网络、交易所 |
| `entropy_arb/feeds.py` | 官方 websocket 行情订阅 | websockets、book | 下单 |
| `entropy_arb/venue_hl.py` | Hyperliquid 腿（Entropy、tradexyz）：找市场、IOC 吃单、对账 | aiohttp、签名 SDK | 引擎策略状态 |
| `entropy_arb/venue_lighter.py` | Lighter 腿（主网、Robinhood 链）：市价单、异步结算、对账 | aiohttp、签名 SDK | 引擎策略状态 |
| `entropy_arb/engine.py` | 双交易所策略主循环：扫描、执行、对冲、对账 | 上面各模块 | 直接读 YAML / `.env` |
| `entropy_arb/recorder.py` | 分钟级盘口采集 | book | 策略与下单 |
| `entropy_arb/dashboard.py` | 终端仪表盘（只读引擎状态） | rich | 下单、改状态 |
| `tools/analyze.py` | `minutes.csv` → 阈值建议 | 标准库 | 网络、交易所 |
| `tools/replay.py` | `minutes.csv` + `config.yaml` → 按引擎同口径回放触发次数与理论净收益 | config、book、标准库 | 网络、交易所、engine |
| `tests/` | pytest 覆盖配置、盘口、采集、引擎、仪表盘、阈值分析与离线回放 | 被测模块 | 真实交易所与网络 |

## 不变量（任何任务都不能破坏）

- 一次套利两腿并发发出；任一腿结果未知就转对账，不留裸腿。
- 门槛用可成交价（买一对卖一）且含双边吃单费；一次往返净赚 ≥ `upper + lower` bps。
- 成交流程只有一条：先 `--record-only` 采集、`tools/analyze.py` 定阈值，再实盘。
- 配置严格校验，未知键名是启动错误，不静默忽略。
- 密钥只在 `.env`，不进 `config.yaml`、不进仓库。

## 当前阶段

采集、阈值分析、离线回放与实盘路径代码均已具备，尚未实盘运行过；下一里程碑（待所有者确认）。
