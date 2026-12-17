# CryptoScholar

面向密码学研究的 AI 多智能体 Harness（参考 Google DeepMind / Google Research **Cogentic** 架构），支持**任意密码学大方向或细分方向**。

> **核心理念：用户只负责选题，其余全自动。**
> `给出研究方向` → `AI 文献扫描与五层查新` → **`用户拍板选题`** → `AI 全自动完成证明、对抗验证、实验/形式化核验、英文 LaTeX 撰写编译、三方盲审返修与最终审计` → `交付匿名包与内部作者包（不自动外发投稿）`

## 快速开始

1. 克隆完整仓库（保留 `.agents/` 目录和 `.claude/` 下的相对符号链接），准备 Python 3.9+（纯标准库，无需配置额外 API Key）。
2. 在仓库根目录打开 Codex、Antigravity 或 Claude Code。按[客户端入口表](docs/agent-setup.md)选择主控技能，只需给出研究方向。系统会自动调研、查新并列出候选，等待你选题。
3. 核对候选后，用实际项目名和课题编号替换示例中的占位内容。

```text
选择 <项目名> 的 T01@1，按全自动模式推进直至交付成稿。
```

仅需查新、检查证明或审稿时使用 `crypto-verify`，不会启动研究或消耗轮次。

## 多 Agent 协作

协调器按[轮次协议](docs/research-rounds.md)分派工作。多条路线先用 `screen` 排查重复任务和共同的参数障碍，再为不同证明策略准备隔离上下文。技术判断保留独立证明重建、反例审查、横向复核和查新。引理经隔离复验后才能入账，成稿每次换版都要重新三方盲审。

主控在用户选题后显式提交 `mode="autonomous"`。直接操作命令行时，省略该字段会进入分批模式。预算和停止条件见[研究轮次](docs/research-rounds.md)。工具按事件生成计划，由宿主 Agent 执行。缺少必要材料或隔离条件时记录阻塞，核心贡献改变须重新选题。

## 文档导航

- **协议与架构**：[文档索引](docs/README.md) · [总体架构](docs/architecture.md) · [Cogentic 适配](docs/cogentic-design.md) · [客户端设置](docs/agent-setup.md) · [状态与验证工具](docs/state-tools.md)
- **技能与提示词**：[crypto-scholar（主流程）](.agents/skills/crypto-scholar/SKILL.md) · [crypto-verify（只读复核）](.agents/skills/crypto-verify/SKILL.md) · [协调器提示词](prompts/orchestrator.md)
- **验收与维护**：[手工验收案例](examples/research-workflow/README.md) · [维护指南与测试命令](AGENTS.md) · [调度与开销复算](benchmarks/context-cost-v1/README.md)

> 注：本地工具仅校验文件、状态、数值/符号一致性与静态占位；数学证明正确性、文献检索充分性及目标会议/期刊的 AI 投稿政策仍需研究者最终核查，系统不代为外发投稿。
