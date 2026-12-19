# 术语

| 术语 | 含义 |
| --- | --- |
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
