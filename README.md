# CryptoScholar

面向密码学研究的 AI 多智能体 Harness（参考 Google DeepMind / Google Research [Cogentic](https://arxiv.org/html/2609.40324v2) 架构），支持**任意密码学大方向或细分方向**。

> **你决定研究课题和核心贡献。** 主控在授权范围内协调研究、验证与写作，成果交给作者审核。
> 给出方向 → 文献检索与候选查新 → 用户选题 → 研究与独立复核 → 锁定目标和大纲 → 编译预检 → 四方盲审与终审 → 本地交付

## 快速开始

准备 Python 3.9+ 和支持技能的 Agent 客户端。状态工具使用 Python 标准库，无需单独配置模型 API Key。稿件编译与 PDF 检查还需要本地 TeX 和 Poppler，见[环境预检](docs/agent-setup.md#环境预检)。

```sh
git clone https://github.com/CyRofan/crypto-scholar.git
cd crypto-scholar
```

在客户端中打开完整的仓库根目录。新建会话，确认客户端能读写项目文件、运行命令、检索公开文献并使用独立上下文。入口未显示时参见[客户端设置](docs/agent-setup.md)。

**第 1 步　说明你想研究或改进什么**

可以只给研究方向，也可以附上参考文献。以下示例任选一种。

```text
帮我启动一个密码学研究，方向是格基门限签名。
```

如果已有参考文献，可以直接上传一篇或多篇论文，再说明改进目标。

```text
参考我上传的几篇论文，研究如何在保持安全模型不变的前提下减少通信轮数。
```

也可以把 PDF、Word（.docx）、LaTeX、Markdown 等文献放在仓库根目录的 `references/` 第一层。**新研究会自动筛读与研究方向相关的文献，无需在提示词中写出目录名。** 例如：

```text
研究如何减小门限签名的尺寸，尽量不增加验证时间。
```

目录不存在或为空时照常启动。附件和另行指定的资料会一起考虑。若想跳过默认目录，可说“这次忽略 references/”。恢复已有项目时不会自动重扫。

`references/` 已加入 Git 忽略规则。新建研究时，工具会读取支持的文件来校验和去重，AI 会查看候选内容以判断相关性。请只放入允许 AI 读取的资料。

**附件和 `references/` 仅供参考。** 默认情况下，AI 还会围绕你的目标检索公开文献，查找后续工作和其他技术路线，独立查新后列出候选课题。若只希望分析所给材料，请在提示词中明确说明。

无需手动登记文献。文件解析能力取决于客户端，详见[文献输入说明](docs/state-tools.md)。

**第 2 步　从候选课题中选一个**

在同一会话中回复课题序号或标题即可。

```text
我选第 2 个课题。
```

选定后，主控根据证据推进研究。若需要改变核心贡献，会请你重新选题。工具会检查流程与文件一致性，学术结论仍需独立复核。

> 仅需查新、检查证明或审稿时，使用[只读技能 `crypto-verify`](docs/agent-setup.md)，不会启动研究或消耗轮次。

## 查看或继续已有研究

忘记项目名时，在仓库根目录运行 `python3 -B tools/harness.py list`。把下表中的 `demo` 换成列出的项目名。

| 目的 | 在客户端中说 |
|---|---|
| 只看进度 | 检查 demo 的进度、证据和剩余轮次，暂不推进。 |
| 继续研究 | 从 demo 的检查点继续，先核对已完成的工作。 |

若列表为空，先确认仓库位置和项目目录。研究记录默认保存在本机的 `runs/`，换机时请按[恢复步骤](docs/project-state.md#恢复次序)交接。

核对检查点后，可用 `python3 -B tools/harness.py plan demo --compact` 查看精简计划。查看证明依赖和角色用量见[证明图与成本](docs/state-tools.md#contract-12-证明图与成本)。[影子调度](docs/research-rounds.md#影子调度)仅提供对照建议。

## 多 Agent 协作

协调器按[轮次协议](docs/research-rounds.md)派发隔离任务。研究者核对原始证据，审稿人独立判断，协调器负责写入与恢复。中断后先检查已有回执，再按[恢复步骤](docs/project-state.md#恢复次序)补齐缺失任务。

主控在用户选题后显式提交 `mode="autonomous"`。直接操作命令行时，省略该字段会进入分批模式。预算和停止条件见[研究轮次](docs/research-rounds.md)。工具按事件生成计划，由宿主 Agent 执行。缺少必要材料或隔离条件时记录阻塞，核心贡献改变须重新选题。

## 文档导航

- **维护与验收**：[工作区交接](docs/status.md) · [模板来源](venues/README.md)
- **协议与架构**：[文档索引](docs/README.md) · [总体架构](docs/architecture.md) · [客户端设置](docs/agent-setup.md) · [状态与验证工具](docs/state-tools.md)
- **技能与提示词**：[crypto-scholar（主流程）](.agents/skills/crypto-scholar/SKILL.md) · [crypto-verify（只读复核）](.agents/skills/crypto-verify/SKILL.md) · [协调器提示词](prompts/orchestrator.md)
- **写作与交付**：[论文模板](templates/README.md) · [投稿规范](docs/publication.md) · [导出与验包](docs/state-tools.md#终审导出与独立验包)

> `ready` 表示待作者审核。内部报告保留定位理由和未核风险，系统不会自动投稿。
