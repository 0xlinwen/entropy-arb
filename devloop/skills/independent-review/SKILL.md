---
name: independent-review
description: 派发方审送审任务时用：给子代理交代独立 worktree、完整 40 位提交号、核对项和结论格式，先复跑它的复现再 audit。
---

# Skill: independent-review

**何时用**：任务送审（状态 送审 / review），派发方要审它的提交时。`audit-brief` 标“轻审查”的不派独立审查，按 `knowledge/PREFERENCES.md`「审查与合并」处理。
**不在共用检出 checkout**：每条审查在独立 worktree 里做，不碰派发方当前分支。

## 步骤
1. 派一个子代理，交代这几项：
   - 基线（main 上的基点）和提交都给完整 40 位 SHA；用 `git worktree add <临时目录> <40 位提交>` 建独立检出，审完 `git worktree remove <临时目录>`。
   - 任务范围和要求：简报里的 scope、验收、验证命令。
   - 重点核对：改动都在 scope 内、说明和代码对得上、测试是真断言（不是恒过）、安全红线没放宽。
   - 要它实跑测试，再临时改坏一处，确认检查真会红，然后改回。
2. 要它给结论：`approve` 或 `changes_requested`。问题逐条写 文件:行、复现命令、实际输出、应有输出，不写“建议优化”。
3. 派发方先照它给的复现命令自己跑一遍，对上了再 `audit`；对不上先查审查方法。
4. `changes_requested` 返工最多两轮：写清要改成什么，不列可选方案。

## 判据
- 每条问题都能照复现命令复现，带实际输出。
- 结论只有 approve / changes_requested；approve 前测试在子代理的 worktree 里真跑过。

## 失败
- 复现跑不出它说的结果：退回让子代理重给，不自己猜。
- worktree 建不起来（依赖、权限）：写进审查结论，不改成在共用检出审。
- 返工两轮还不过：交派发方定，不继续返工。
