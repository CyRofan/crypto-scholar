# Crypto-Harness

格基公钥密码研究工作区 · 第三阶段

用 Codex Desktop 或 Antigravity Desktop 打开本目录，在聊天里调用当前模型。你选择课题、决定是否更换核心贡献，并负责最终学术审核与投稿。研究过程用本地文件保存，无需模型 API 或模型 CLI。

## 第一次使用

在任一桌面端打开完整的 `Crypto-harness` 目录，新建会话。两个项目级 Skill 共用同一份研究记录。无需全局安装，状态工具使用 Python 3.9+ 标准库。

| 入口 | 适用场景 |
|---|---|
| [crypto-harness](.agents/skills/crypto-harness/SKILL.md) | 自主选题、确认课题、研究推进、跨端续跑、论文准备 |
| [crypto-verify](.agents/skills/crypto-verify/SKILL.md) | 只读查新、归约系数核对、证据一致性检查、独立审稿 |

Codex 可显式输入 `$crypto-harness` 或 `$crypto-verify`。Antigravity 可直接用名称指定。两端都可复制下方整段。只想了解流程时先做[离线演练](examples/validation-cases/README.md)。

```text
请使用 crypto-harness 启动格基公钥密码选题，并用本地状态工具记录项目。
允许在桌面端调用原生子代理做独立检索和复核，检索公开资料，
在本项目内保存研究记录并运行必要的本地计算。不要调用模型 API 或模型 CLI。
优先列出三个证据充分的方向，另留一个高风险方向，不足就少列。
列出最可能推翻每个贡献的已有工作和检验方法。给出推荐顺序后等我选择。
```

获取选题表后，用实际路径和编号替换示例。

| 目的 | 复制到桌面聊天 |
|---|---|
| 选题 | 使用 crypto-harness。选择 demo 的 T02@1，允许原生子代理独立研究和复核，开始均衡模式。 |
| 继续或换端 | 使用 crypto-harness 恢复 demo，核对检查点后继续，允许原生子代理独立复核。 |
| 仅查状态 | 使用 crypto-verify 检查 demo 的检查点、证据与依赖，不修改文件。 |
| 只查新 | 使用 crypto-verify 复查 demo 的 C02@1，允许独立子代理，不推进轮次。 |
| 只审稿 | 使用 crypto-verify 针对 demo 的 M01@1 执行三份独立审稿，允许原生子代理，不改稿。 |

每次结束看项目的 `STATE.md`，尤其是阻塞项、剩余轮次和下一步。核对“已验证”对应的命题版本与复核凭据，以及“未发现覆盖”对应的检索范围。允许没有达标成果。

## 导航

| 任务 | 文档 |
|---|---|
| 理解流程 | [系统架构](docs/01-系统总体架构.md) · [Cogentic 适配](docs/02-Cogentic机制分析与适配.md) |
| 找问题 | [自主选题](docs/03-自主选题与评价规范.md) · [查新](docs/04-文献检索与新颖性审查.md) |
| 研究和复核 | [多代理协议](docs/05-多代理研究与验证协议.md) · [格密码检查表](docs/06-格密码专项研究规范.md) |
| 记录和交付 | [知识管理](docs/07-知识管理与跨会话恢复.md) · [写作与投稿](docs/08-论文撰写与投稿规范.md) · [桌面端操作](docs/09-桌面端使用指南.md) |
| 交给模型执行 | [总提示词与角色入口](prompts/MASTER.md) · [空白模板](templates/README.md) · [验收用例](examples/validation-cases/README.md) |

## 检查与边界

第三阶段提供[真实论文盲测报告](bench/lattice-v1/README.md)和[离线复算方法](bench/lattice-v1/replay.md)。先做盲测时只读[考生指令](bench/lattice-v1/protocol.md)及指定题面。不要向审查者发送报告或答案。

详见[状态与验证工具](docs/10-状态与验证工具.md)。研究材料保存在 `runs/`，包含隐藏日志。备份时复制整个项目目录。验证结果表示文件和流程记录是否一致，研究者还须核实证据内容、审查独立性和学术结论。

维护者可用 `python3 -B -m unittest discover -s tests -v` 在临时目录运行离线回归测试。测试只使用合成记录。工具不在后台调度模型，不会启动真实课题、外发论文或自动投稿。
