# 术语

| 术语 | 含义 |
| --- | --- |
| 任务 | 可验收的工作单元，`state/tasks/<编号>-*.md`（WS 任务 `CLD-xxxx`，本地任务 `T-xxxx`） |
| 简报 | 给执行端的上下文包（`task brief`） |
| 交接 | 关闭前的结论：摘要、发现的问题、验证、长期结论必填，其余有就写 |
| 租约 | 领取后的独占期，过期可接管 |
| 门禁 | `done` 的硬检查：验收、验证、交接、改动边界、已合最新 main |
| 循环 | status → claim → 实现 → `devctl lean done`（程序收尾：合 main、verify、交接、送审） |
| 任务线 / 沟通线 | 设备桥每仓库的两条线：任务线拉任务并执行，沟通线只讨论 |
| 任务包 | 沟通线在对话里给出的任务内容（JSON），所有者确认后才建任务 |
| 标签 | 任务的分类标签（`--module`），不要求目录 |
| 踩坑 | 可复现的问题 + 根因 + 处理 + 防再犯 |
| 约束 | 跨任务红线（`CONSTRAINTS.md`） |
| ADR | 有取舍的决策记录 |
| 豁免 | 显式跳过门禁并留痕 |
| premium_bps | 可成交溢价：Entropy 价 / 对冲腿价 − 1，乘 10000；负值表示 Entropy 便宜 |
| 中枢（midline_bps） | 溢价的常态水平，由 `logs/minutes.csv` 实测后填进 `config.yaml` |
| 上下带（upper_bps / lower_bps） | 中枢两侧的入场带宽；触发门槛用可成交价并含双边吃单费 |
| 对冲腿 | 与 Entropy 配对的那条腿，`--hedge` 三选一：`lighter` / `lighter-rh` / `tradexyz` |
| 采集模式（--record-only） | 只记录盘口，不跑策略、不下单、不需要密钥 |
| minutes.csv | 采集器写的分钟级盘口数据（默认 `logs/minutes.csv`） |
| 库存阶梯 | 仓位超过上限的 `floor_frac` 后，同向加仓需要线性递增的额外溢价 |
| 持续性闸门 | 信号需持续 `premium_persist_sec` 才触发，过滤单 tick 假信号 |
| 净敞口对冲 | 两腿成交不对等时，立刻用 reduce-only 单削掉差额 |
| 对账 | 每 `reconcile_sec` 用链上仓位校正本地记录 |
