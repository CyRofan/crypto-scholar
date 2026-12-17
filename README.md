# CryptoScholar

面向密码学研究的 AI 多智能体 Harness（参考 Google DeepMind / Google Research **Cogentic** 架构），支持**任意密码学大方向或细分方向**。

> **核心理念：用户只负责选题，其余全自动。**
> `给出研究方向` → `AI 文献扫描与五层查新` → **`用户拍板选题`** → `AI 全自动完成证明、对抗验证、实验/形式化核验、英文 LaTeX 撰写编译、三方盲审返修与最终审计` → `交付匿名包与内部作者包（不自动外发投稿）`

## 核心特性

- **选定即全自动闭环**：用户选定课题后默认进入 `mode="autonomous"`（默认安全上限 12 轮、每轮最多 4 条并行路线 `A`–`D`、最多 5 次纯文字返修），由 `harness.py plan` 确定性调度规划器持续驱动，不再中途停等审批；仅在交付成稿（`ready`）、整题证伪/覆盖需重选（`reselect`）或触达安全上限时停下汇报。
- **完整 Cogentic §2.1–§2.5 机制**：
  - **独立历史摘要员（§2.1）**：每条并行路线由独立 `summarizer` 生成隔离简报（`begin.briefs`），消除群体思维；
  - **对抗式三层验证（§2.2）**：独立单稿重建（`proof`）+ 反例挖掘（`adversary`）+ 横向盲点复核（`cross`），禁用多数票掩盖技术缺口；
  - **引理抢救与子目标树（§2.3）**：`ledger` 从失败/成功草稿抢救引理，经 `pack --role lemma` 隔离复验后入账并维护 `subgoal` DAG，来源撤回自动重开下游子目标；
  - **过程级自适应（§2.4）**：`advisor` 诊断跨轮失败模式并持久化 `prover_directives` / `verifier_directives`，自动注入后续研究员与审查者；
  - **择优与成稿审计（§2.5）**：多条已验证结果横向择优后，自动完成投稿定位、写稿编译、三方盲审返修与静态+人工终审。
- **密码学专项确定性工具（Python 3.9+ 标准库，无模型依赖）**：
  - `bound`：非负线性链/分支 DAG 归约系数与时间/查询资源预算精确符号核验；
  - `crypto`：域/群阶与 2-adic FFT 阶（`field_group`）、生日/海绵界（`birthday`）、可靠性与 Fiat-Shamir 误差（`soundness`）、Rényi 散度损耗与高斯偏移最优阶（`renyi`）、混合游戏跳转链（含 QROM O2H 平方根损失、Rényi 逆向合成与具体参数平凡界 `vacuous` 检测，`game_hop`）；
  - `lattice`：环与 NTT 同余、高斯 $\sigma/s$ 口径与 Banaszczyk 尾界、有限离散精确卷积；
  - `formal`：Lean 4、EasyCrypt、CryptoVerif、ProVerif、Tamarin 形式化文件的占位（`sorry`/`admit`/`unsafe`）与公理可信基静态扫描；
  - `audit-manuscript`：LaTeX 引用/BibTeX、匿名泄露、明文 PDF 元数据、编译日志及主主张 `claims-map` 全覆盖扫描。

## 快速开始

1. 克隆完整仓库（保留 `.agents/`），准备 Python 3.9+（纯标准库，无需配置额外 API Key）。
2. 在支持本地文件读写、终端执行、隔离子代理与公开检索的 Agent 客户端（如 Antigravity、Codex、Claude Code、Cursor 等）中打开仓库根目录。
   - 原生支持 `.agents/skills/` 的客户端（如 Antigravity、Codex）直接用自然语言对话即可触发；其他客户端可在开头加 `使用 crypto-scholar`（详见[客户端设置](docs/agent-setup.md)）。
3. **两步启动完整研究**：

```text
# 第 1 步：给出方向，AI 调研查新后停在“待选择”等你拍板
帮我启动一个密码学研究，方向是格基门限签名，先调研查新并给出候选课题。
```

```text
# 第 2 步：选定编号后，AI 全自动跑完证明、验证、写稿、审稿与终审
选择 <项目名> 的 T01@1，按全自动模式推进直至交付成稿。
```

> 若仅需单独查新、核对证明/形式化文件或审稿而不创建项目，可在提示词开头注明 `使用 crypto-verify`（对应 [crypto-verify](.agents/skills/crypto-verify/SKILL.md)）。

## 文档导航

- **协议与架构**：[文档索引](docs/README.md) · [总体架构](docs/architecture.md) · [Cogentic 适配](docs/cogentic-design.md) · [客户端设置](docs/agent-setup.md) · [状态与验证工具](docs/state-tools.md)
- **技能与提示词**：[crypto-scholar（主流程）](.agents/skills/crypto-scholar/SKILL.md) · [crypto-verify（只读复核）](.agents/skills/crypto-verify/SKILL.md) · [协调器提示词](prompts/orchestrator.md)
- **验收与维护**：[手工验收案例](examples/research-workflow/README.md) · [维护指南与测试命令](AGENTS.md)

> 注：本地工具仅校验文件、状态、数值/符号一致性与静态占位；数学证明正确性、文献检索充分性及目标会议/期刊的 AI 投稿政策仍需研究者最终核查，系统不代为外发投稿。
