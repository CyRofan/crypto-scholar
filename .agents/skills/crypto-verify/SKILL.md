---
name: crypto-verify
description: 对 CryptoScholar 密码学研究进行专项只读验证，包括文献覆盖链、各方向安全证明与攻击分析、游戏跳转与 Rényi 散度复算、形式化证明静态审计、实验复现、研究检查点和稿件审计。用于只查新、只审稿、查证据或查推导，不启动新课题。
---

# 独立审查密码学研究

在包含本技能的项目根目录操作。保持只读，不推进轮次、不更新日志、不改稿。未经用户明确授权，不得调用外部模型 API 或模型 CLI。不能根据同一会话的多次回答声称独立复核。 支持缓存的诊断命令加 `--no-cache`，不得登记补件、修复视图或写入恢复事件。

1. 确认待审对象、研究方向与版本。隔离审稿或离线演练只看指定材料，跳过可能透露交接备注和其他评审意见的状态命令。普通项目核查按[工具手册](../../../docs/state-tools.md)运行 `python3 -B tools/harness.py verify 项目名`。仅在需要且允许读取历史时再运行 `status` 或 `plan`。只有给定材料时也可单独审查，不创建项目。
2. 按用户范围选择以下角色，并实际检查原文或推导。只要求项目完整性检查时报告文件校验和阶段即可。
   - 查新用[五层审查](../../../prompts/discovery/novelty-reviewer.md)。给出定理版本、前提映射、资源损失与剩余命题。用 `novelty` 核对字段，用 `bound` 检查适用的非负线性/分支界，禁止把系数比较当作实际归约证明。
   - 技术复核用[单稿](../../../prompts/verification/proof-verifier.md)、[反例](../../../prompts/verification/counterexample-reviewer.md)或[横向复核](../../../prompts/verification/cross-reviewer.md)。执行[通用验证规范](../../../docs/cryptography-verification.md)与对应[领域画像](../../../docs/domain-profiles.md)（格密码方向一并核对[格密码专项规范](../../../docs/lattice-cryptography.md)），必要时用 `bound`、`crypto`（`field_group`、`birthday`、`soundness`、`renyi`、`game_hop`/`game_sweep` 含 `forking`/`multi_instance`/QROM O2H/逐跳瓶颈与平凡化检测、`folding`、`symmetric_attack`、`threshold`）、`lattice`（`ring_ntt`、`gaussian`、`convolution`、`smoothing`、`rejection_sampling`、`core_svp`）或 `formal`（Lean 4/EasyCrypt/CryptoVerif/ProVerif/Tamarin 占位与公理扫描）复算。
   - 复现实验用[实验员](../../../prompts/research/experimenter.md)。只在授权范围内用临时目录重算，不改项目证据。无重跑条件则列出限制。
   - 模拟审稿按[四种审稿角色](../../../prompts/review/referee.md)在可用的独立上下文分别进行。单一指定角色只做该项。成稿检查按[审计清单](../../../prompts/review/manuscript-auditor.md)，先用 `audit-manuscript --no-cache` 做 LaTeX 引用、匿名、日志与核心主张映射扫描（默认使用冻结映射，另行指定时传 `--claims-map`），如涉形式化再运行 `formal`。
3. 输出结论、证据路径与版本、检查范围、阻塞项、可能受影响的依赖链和最小复验条件。校验失败时禁止放行，必要时建议协调器撤回，不能自行合入结果。明确区分“记录内部一致”与技术结论。
