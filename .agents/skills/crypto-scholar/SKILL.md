---
name: crypto-scholar
description: 在 CryptoScholar 工作区按用户指定的大方向或细分方向发现密码学论文选题；用户拍板选定课题后，全自动完成多轮数学证明、独立验证、实验/形式化核验、英文 LaTeX 撰写编译、三方盲审返修与最终审计，直至交付待作者审核成稿。用于启动、选择、继续、暂停及管理研究。单独查新、审稿或检查既有成果用 crypto-verify。
---

# 组织密码学研究（用户只选题，其余全自动）

以包含本技能的项目根目录为工作目录。从本文件向上三级可找到 [主协议](../../../prompts/orchestrator.md) 和 [本地工具手册](../../../docs/state-tools.md)。先读这两份，按阶段与研究方向读取[领域画像](../../../docs/domain-profiles.md)及角色提示词。默认使用当前宿主 Agent 配合隔离原生子代理驱动（`tools/` 保持无模型依赖）；未经用户明确授权，禁止调用外部模型 API/CLI、自动投稿或公开未发表材料。

- 区分启动、查看、选择、继续与离线演练。查看和演练不得写入。实际研究用 `python3 -B tools/harness.py` 操作项目。未指定项目先用 `list` 消除歧义。仅在新建时使用 `init`，不要把旧项目当作空目录初始化。
- **阶段一（发现与用户选题）**：新项目先从用户提示词提取研究方向（大方向 `domain` 与可选细分方向 `focus`、适用领域画像 `profiles`、约束 `constraints` 及细分专项必查项 `checklists`），通过 `scope` 事件登记；若用户未指定任何研究方向，先请用户明确大方向或更细方向，不默认限定为格密码。再组织文献扫描和独立五层查新，先登记来源 `S`，保存带版本的候选档案与独立查新报告，用 `rank` 检查评分、按 `offer` 记录（`clear` 课题须附 `paths`、`scope` 和独立 `audit`）。最多三个稳健题和一个高风险题。**报告候选与局限后停在用户选择处，绝不代用户选题。**
- **阶段二（选定后全自动闭环）**：收到用户选题后，先 `verify` 和 `status` 核对课题版本与依赖，执行 `select` 并默认启用全自动模式（`"mode":"autonomous"`，默认安全上限 12 轮、每轮最多 4 条并行路线 `A`–`D`、最多 5 次文字返修；仅当用户明确要求分批人工确认时才用 `"supervised"`）。此后**不再中途停等审批**，每落盘一步即运行 `python3 -B tools/harness.py plan <项目名>` 获取下一步确定性调度计划，只要 `autonomous_continue` 为 `true` 就持续推进：
  - 按 Cogentic §2.1–§2.5 完整闭环运行：拆解子目标 `subgoal` → 每路线独立 `summarizer` 生成隔离简报并随 `begin.briefs` 冻结 → 并行 `researcher` 探索与 `experimenter` 计算/形式化检查 → 并行独立 `proof`（单稿重建）与 `adversary`（反例审查）→ 独立 `cross`（横向复核）→ `ledger` 抢救引理并用 `pack --role lemma` 隔离复验、登记 `L`/`D` → 独立 `novelty` 重查 → `advisor` 诊断并持久化 `prover_directives`/`verifier_directives`（`close`/`adapt`）→ 结算并登记 `C`；
  - 优先用确定性工具 `bound`、`crypto`（含 `game_hop`、`renyi`、`field_group`、`birthday`、`soundness`）、`lattice` 与 `formal`（Lean 4/EasyCrypt/CryptoVerif/ProVerif/Tamarin 零占位扫描）核验具体参数非平凡性与证明关键跳；
  - 获得满足核心承诺与子目标的最强 `C` 主张后，自动运行 `venue` 定位 → `write` → `writer` 撰写英文 LaTeX 与编译 PDF → `manuscript` → 并行 3 份独立盲审 `referee`（`correctness`/`novelty`/`fit`）→ 自动分流返修/返工（技术缺口 `withdraw`+`reopen` 回研究，纯表述 `revise` 回写作）→ 定稿前跑 `audit-manuscript`（含 `claims-map` 全覆盖检查）与 `formal` 静态扫描 → 独立 `auditor` 终审 → `finish` 停在 `待作者审核`（`ready`）。
- **合法退出与写操作规范**：每条写操作用最新 `rev` 和 `apply --at`，每步立即落盘，用 `note` 保存交接。不得直接编辑 STATE.md、日志、锁或已冻结文件。所有角色任务包均用 `pack`（支持全部 15 角色）生成并核对 `excluded_contexts`；无法隔离时暂停相关步骤并输出新会话交接包。仅在到达 `ready`、整题彻底证伪/覆盖需 `reselect` 另选新题、或触达安全轮次上限/无区分检验时停下向用户完整汇报。
- 结束前复读 `verify`、`plan` 和 STATE.md，中文汇报研究方向、模式、子目标进度、实际证据、产物路径与下一步。结构检查成功不意味着数学正确或查新无遗漏，严禁自动外发投稿。
