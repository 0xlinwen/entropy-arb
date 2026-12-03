---
name: devctl-loop
description: 在本仓库做任何开发（领任务、改代码、收尾）时用，按精简模式或人工收尾走完一轮。
---

# Skill: devctl-loop

**何时用**：在本仓库做任何开发。
**前提**：`devloop/bin/devctl` 可用；读 `AGENTS.md`。

## 默认：精简模式（桥起的执行者）
1. `devctl task next --agent <你> --claim`；读 `brief`。
2. 改代码，跑简报里的验证命令；每做完一步，在下一次工具调用同一轮 `report(step=k)`。
3. `devctl lean done "<三五句说明>"`：它提交改动、写 summary；合 main、verify、交接、送审由程序收尾。

## 人工收尾（没有程序收尾时）
1. `devctl status`；无任务就停。
2. `devctl task next --agent <你> --claim`；读 `brief`。
3. 每做完一步记进度：`devctl task note <id> --message "做了什么/结果/下一步"`。
4. `devctl task verify <id>`。
5. `git fetch origin && git merge origin/main`，有冲突就解决并重跑验证。
6. `accept A1…` → `handoff --from <文件>` → `done`。

## 判据
- 默认模式看简报里的验收和验证命令；人工收尾过 `devloop/PROTOCOL.md`「门禁（done）」。
- `devctl check` 0 错误（记账类警告按提示补）。

## 失败
- 卡住：`devctl lean done "<说明>" --blocked "原因"`（人工收尾用 `blocked --reason`），不要猜。
- 验证失败：修完重跑；默认模式不要自己跑收尾。
