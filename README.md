# CryptoScholar

参考 Google DeepMind / Google Research **Cogentic** 架构设计的密码学 AI 多智能体研究 Harness，支持**任意密码学大方向或细分方向**。在 Agent 客户端打开本仓库后，给出方向即可自动完成选题查新；**用户只负责从候选题中拍板选题，选定后的数学证明、对抗验证、引理抢救、计算与形式化检查、英文 LaTeX 撰写编译、三方盲审返修与最终审计全部由 AI 全自动跑完**，最终交付匿名投稿包、内部作者包与中文研究总结（不自动外发投稿）。

## 核心特性（Cogentic + 密码学深度优化）

- **用户只选题，其余全自动**：选定课题后默认启用 `mode="autonomous"`（默认单题 12 轮安全上限、每轮最多 4 条并行路线 `A`–`D`、最多 5 次纯文字返修），协调器通过 `harness.py plan` 确定性调度规划器自动推进全闭环，不再中途频停索要人工审批。仅当成稿通过全部审计（`ready`）、整题被证伪/覆盖需重选（`reselect`）或触达安全上限时停下汇报。
- **完整 Cogentic §2.1–§2.5 机制**：
  - **独立历史摘要员（§2.1）**：每条并行路线由独立 `summarizer` 生成隔离简报（`begin.briefs`），消除多线程群体思维；
  - **对抗式三层验证（§2.2）**：单稿重建（`proof`）+ 反例挖掘（`adversary`）+ 横向盲点复核（`cross`）均须独立上下文通过，禁用多数票覆盖技术缺口；
  - **引理抢救与证明子目标树（§2.3）**：`ledger` 从失败和成功草稿中抢救可独立成立的引理，经 `pack --role lemma` 隔离复验后入账并推进 `subgoal` DAG，来源撤回时自动重开下游受影响子目标；
  - **过程级自适应指令（§2.4）**：`advisor` 诊断跨轮失败模式与审查盲点，通过 `adapt`/`close` 持久化 `prover_directives` 和 `verifier_directives`，自动注入后续全部研究员与审查者；
  - **最优结果选择与成稿审计（§2.5）**：多条已验证结果按假设、紧致度与具体代价择优后自动定位目标、写稿编译、三方盲审返修并通过静态+人工终审。
- **密码学专项确定性验证器（纯 Python 标准库，无模型依赖）**：
  - `bound`：非负线性链与分支 DAG 归约系数及时间/查询资源预算精确符号核验；
  - `crypto`：有限域/群阶与 2-adic FFT 阶（`field_group`）、生日/海绵界（`birthday`）、可靠性与 Fiat-Shamir 误差（`soundness`）、**Rényi 散度与安全比特损耗及高斯偏移最优阶**（`renyi`）、**混合游戏跳转链（含 `identical_until_bad`、Hybrid、QROM O2H 平方根损失、Rényi 逆向合成与具体参数平凡界 `vacuous` 检测）**（`game_hop`）；
  - `lattice`：环与 NTT 同余、高斯 $\sigma/s$ 口径与 Banaszczyk 尾界、有限离散分布精确卷积；
  - `formal`：Lean 4、EasyCrypt、CryptoVerif、ProVerif、Tamarin 形式化文件的注释剥离静态扫描（检测 `sorry`/`admit`/`unsafe` 占位并提取全部 `axiom` 可信基清单）；
  - `audit-manuscript`：LaTeX 引用/BibTeX、匿名泄露、明文 PDF 元数据、编译日志及主主张 `claims-map` 全覆盖扫描。

## 快速开始

1. 克隆或下载完整仓库（保留隐藏目录 `.agents/`），本地准备 Python 3.9+（仅用标准库，无需额外配置模型 API Key）。
2. 在支持本地文件读写、终端执行、隔离子代理和公开检索的 Agent 客户端（如 Antigravity、Codex、Claude Code、Cursor 等）中打开仓库根目录。
3. 直接用自然语言开始对话即可：
   - 支持 `.agents/skills/` 自动发现的客户端（如 Antigravity、Codex）**无需提及技能名**，直接说明意图和方向即可触发。
   - 其他客户端可在提示词开头注明 `使用 crypto-scholar`（研究主流程）或 `使用 crypto-verify`（只读复核），详见[客户端设置](docs/agent-setup.md)。

## 使用示例

### 1. 启动选题（给出方向，AI 调研后等你拍板）

```text
帮我启动一个密码学研究，方向是格基门限签名，先帮我调研查新并给出几个候选课题。
```

```text
使用 crypto-scholar 启动选题，研究方向：对称密码分析，聚焦 Poseidon2 / Anemoi 等 ZK 友好哈希的代数分析，排除纯代码实现优化。
联网查新后给出最多 3 个稳健题和 1 个高风险题，等我选择。
```

启动后，协调器会在 `runs/<项目名>/` 下建项并完成文献扫描与独立五层查新，给出候选课题、最强已有工作与潜在覆盖分析，**自动停在“待选择”状态等待你拍板**。

### 2. 选定课题（拍板即全自动跑完全流程）

将示例中的 `demo` 和 `T02@1` 替换为实际返回的项目名与课题编号：

| 场景 | 可直接发送的提示词示例 |
|---|---|
| 选定并全自动跑完 | `选择 demo 的 T02@1，按全自动模式推进完成研究、独立证明验证、写稿编译、三方盲审返修与最终审计。` |
| 调整研究方向 | `把 demo 的研究方向收窄到抗量子 PAKE 的形式化验证，重新扫描并给出候选。` |
| 中断后自动续跑 | `核对 demo 的检查点与 plan，继续全自动推进未完成步骤直至交付。` |
| 查看当前进度 | `只查看 demo 的状态、子目标树、证据完整性和阻塞项，不推进新轮次。` |
| 复查单个贡献 | `使用 crypto-verify，只检查 demo 的 C02@1 是否被已有通用转换覆盖。` |

全自动模式默认单题安全上限 **12 轮**、每轮最多 **4 条并行路线**、最多 **5 次文字返修**（如需老式 3 轮分批人工确认，可在选题时声明“按分批确认模式”）；会话关闭后不会在后台继续运行，`runs/` 默认不进 Git。

### 3. 只读复核与确定性验证（不创建项目）

首次使用或只需单独查新、核对游戏跳转/Rényi/形式化证明、审稿时，可用只读模式（对应 [crypto-verify](.agents/skills/crypto-verify/SKILL.md)）：

```text
使用 crypto-verify，用 crypto game_hop 复算这段 QROM + Rényi 游戏跳转证明在 128 比特安全参数下是否退化为平凡界，不创建或修改研究项目。
```

```text
使用 crypto-verify，用 formal 扫描我的 Lean 4 证明文件是否存在 sorry/unsafe 并列出全部公理，同时核对定理量词。
```

## 更多文档

- 规范与协议：[文档索引](docs/README.md) · [Cogentic 适配](docs/cogentic-design.md) · [客户端设置](docs/agent-setup.md) · [协调器提示词](prompts/orchestrator.md) · [手工验收案例](examples/research-workflow/README.md)
- 技能入口：[crypto-scholar（主流程）](.agents/skills/crypto-scholar/SKILL.md) · [crypto-verify（只读复核）](.agents/skills/crypto-verify/SKILL.md)
- 开发与评测：维护规范、回归测试及盲测复算命令见 [AGENTS.md](AGENTS.md)。

> 注：本地工具只校验文件、状态、数值/符号一致性与静态占位；数学证明正确性、文献检索充分性及目标会议/期刊的 AI 投稿政策仍需研究者在交付后做最终核查，系统不代为外发投稿。
