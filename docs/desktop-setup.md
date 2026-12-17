# 09　桌面端使用指南

## 开始

按[首页快速开始](../README.md)打开完整项目，选择当前桌面模型，先用只读算例检查工具调用。正式选题需要读取文献、运行 Python 并写入项目。Lean、EasyCrypt、Tamarin 等形式化工具与 LaTeX 分别在需要形式化验证和排版时使用。

| 当前入口 | 使用方式 |
|---|---|
| [主控](../.agents/skills/crypto-scholar/SKILL.md) | 启动、确认选题或继续研究 |
| [只读复核](../.agents/skills/crypto-verify/SKILL.md) | 查看记录、检查归约或独立审查，不创建项目 |

## 独立验证

[Codex 子代理说明](https://learn.chatgpt.com/docs/agent-configuration/subagents)介绍在聊天中明确要求委派。[Antigravity 子代理说明](https://antigravity.google/docs/subagents/)解释独立会话与工作区选项。以当前账号、可用能力和实际上下文为准。需要独立复核时显式请求子代理，并检查是否继承作者对话。仅改变角色称谓不构成隔离。

无法创建独立子代理时，在同一桌面端新开干净会话，附待审材料和对应专项提示词。可用下面的交接语。

```text
你是独立复核者。仅读取我指定的任务包及其证据，不读取作者自评或其他审查意见。
按指定角色提示词独立给出结论、逐项依据、缺失材料和任务版本。
不得修改原稿、批准自己的工作或代替协调器更新状态。只返回报告。
```

隔离审查时只交付任务包。`verify` 也可能返回交接备注，`status` 和 `STATE.md` 还可能包含其他评审意见，均由协调器留存；优先使用 `python3 -B tools/harness.py pack 项目名 --role 角色 ...` 生成不含交接备注和禁用文件的干净任务包。将报告交回原会话时，先核对版本和隔离情况，无法确认独立性的报告只计自检。

## 常见限制

| 限制 | 处理 |
|---|---|
| 不能读取本地目录 | 先粘贴总提示词，再附该阶段专项提示词、规则与输入材料，禁用依赖未提供资料的动作 |
| 无写权限 | 用模板输出完整交接包，说明未落盘 |
| 无法检索或只有摘要 | 登记缺失来源和疑点，不能宣称查新完成 |
| 工具或依赖不可用 | 记录未完成的计算及其影响，可继续无关推导 |
| 配额或上下文将尽 | 优先保存最近证据、未完步骤和检查点。恢复后不重跑已完成步骤 |

## 两端使用同一项目

升级到 CryptoScholar 后，确认桌面端实际打开的是 `crypto-scholar` 根目录。若旧会话仍显示改名前的目录，先重新选择工作区。历史提示中的主控技能改用 `crypto-scholar`，不要改写冻结的文档或重建项目。

[Codex Skills](https://learn.chatgpt.com/docs/build-skills) 与 [Antigravity Skills](https://antigravity.google/docs/skills/) 都支持项目级 `.agents/skills/`。本项目提供 `crypto-scholar` 和 `crypto-verify`。打开包含 docs、prompts、tools、templates 和隐藏目录 .agents 的项目根目录，勿只复制技能子目录。无需在两个客户端之间传递密钥。

若旧会话没有发现新技能，重新打开工作区并新建会话。也可以直接说“读取 .agents/skills/crypto-scholar/SKILL.md 并按其中协议执行”。只读验证用 .agents/skills/crypto-verify/SKILL.md。只有客户端有权限访问本地文件与 Python 时才能落盘。

换端时先停止原端写入，在新端说“使用 crypto-verify 核对 demo 的状态，暂不推进”。核对[研究检查点](project-state.md)后，若要继续，明确指定主控技能与项目名。
