---
name: dispatch-and-watch
description: 派任务给本地执行端时用：写具体范围与验证命令、用 hub call 派、同时挂监视，不结束回合干等。
---

# Skill: dispatch-and-watch

**何时用**：把任务派给本地执行端（`dispatch_task`）时，包括部署、只读核对、运维这类。

## 步骤
0. 有规划的工作：规划确认后整批派——按规划「依赖与并行」和每步的“依赖：第 N 步”，先派没有依赖的（同时开），再派下游并把上游任务号填进 depends_on（`hub call --batch` 一次派多个；下游要上游的号就按顺序派）；同时开的任务改的文件不能重叠，重叠就改成有依赖。不等前一个合并再派下一个。
1. 写规格 `规格.json`：具体范围（文件和函数）、验收、验证命令，计划里写一行“测试：0 / 1 / 2 / 3 档”（见偏好里的测试分档）；点名的文件必须落在 `scope` 或 `avoid` 里，两处都没有就改规格；只读 / 核对类任务让执行者把结果写进 `lean done` 的说明（可加 `--anomaly`），不改仓库文件的任务 `verify` 用 `git diff --quiet HEAD`，不要写“只写 devloop/state/artifacts/<号>/summary.md”（worktree 里没有这个目录）。
2. 部署、只读核对、运维这类不改代码的设 `auto_close`（部署再带 `for_task`）。
3. 用 `hub call dispatch_task --file 规格.json` 派，不用会话临时脚本拼参数。
4. 派出后同时挂监视：`hub watch --workspace <工作区> --task <号>`。带 `--task` 默认只推送审 / 卡住 / 失败 / 完成，进度行不推；要看进度加 `--only progress`（如 `--only review,blocked,failed,done,progress`）。监视 30 分钟到期就重挂。本机常驻的派发方常驻跑着看；云端会话派发方要写成收到第一条事件就退出来唤醒会话，再配定时叫醒兜底（写法见 `devloop/docs/runbooks/dispatch-for-executors.md`「监视」，不要接 `| tail` 放后台）。
5. 不结束回合干等：监视在后台跑，派发方接着做下一件事。
6. 送审后按 `independent-review` 审。

## 派出后要改
- 改方向 / 范围 / 验收，执行者还没做到那部分：先 `amend_task` 改已签字段（整份重签），再 `post_message` 带 `interrupt=true` 让它停下、带新要求续跑；续跑简报里有「派发方的最新输入（已验签）」。只 amend 不打断，跑着的会话仍按旧简报做。
- 改需求但执行者已经快做完：不打断，送审后写进返工意见。
- 只补信息、不改方向：`post_message` 不带 `interrupt`，记进度，由执行端只读讨论回答；执行者本轮看不到。
- 取消或改派一个任务前，先查有没有任务的 `depends_on` 指向它（`list_tasks` / `get_task`），有就同时改它们的依赖（`amend_task`）或一起取消，不留永远等着的任务。
- 规划中途改了：还在待开始的下游任务按新规划 amend 或取消重派。

## 判据
- 执行端拿简报就能动手：范围、验收、验证命令都在，不用自己摸底。
- 每个派出的任务都有活着的监视，没有任务无人看管。
- 卡住 / 失败出现时当轮查原因，不等兜底。

## 失败
- 点名的文件不在 scope / avoid：改规格重派，不改执行端范围。
- 监视句柄丢了：`hub pending --workspace <工作区>` 查回任务号，重新挂。
- 30 分钟没动静：当场查状态和日志。
