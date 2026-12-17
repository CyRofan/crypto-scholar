# 09　Agent 客户端使用指南

## 适用条件与开始

按任务核对宿主能力。只读检查、正式研究和交付所需的环境不同。

1. **本地文件读写与命令执行**：能读写工作区文件，并运行 Python 3.9+ 执行 `tools/harness.py`（纯标准库，无模型依赖）。
2. **公开网络检索**：正式选题与查新需要检索公开文献（如 IACR ePrint、arXiv 等）；无联网时仅可做只读推导检查或离线演练。
3. **独立上下文能力（推荐，可降级）**：支持**不继承父会话历史**的原生子代理，用于隔离查新、单稿验证、反例审查、横向复核和四方审稿；不支持时可退化为手动新开干净会话。

## 环境预检

仓库根目录运行以下命令。第一条只列项目，第二条在临时目录编译最小文档、读取并渲染 PDF，也会检查当前目录下的 `references/` 文件。用户排除该目录时，在没有该目录的临时工作目录用脚本绝对路径执行预检。

```sh
python3 -B tools/harness.py list
python3 -B tools/harness.py doctor
```

检查 `ok` 和每项 `checks`。若本机有 Tectonic，探针使用其离线缓存，否则调用 pdflatex。PDF 检查用 Poppler 的 pdfinfo 和 pdftoppm。缺失资源时先修复对应工具。正式模板还要另行编译。

- `--cache` 指定既有目录做临时写入和读回。默认只测临时目录。
- `--require-references` 要求至少一个受检文件，且所有受检文件可读。PDF 还须可解析。空清单不证明可以访问文献。
- `--formal lean` 运行最小证明。EasyCrypt、Tamarin 探针只检查版本命令。`formal` 子命令是静态扫描，不能替代实际证明检查。

## 选择客户端入口

在仓库根目录新建会话，直接使用[首页的两步提示词](../README.md)。主控会自动组织调研与查新。同一会话中可按刚展示的候选顺序或标题选题。若列表已变或指向多个项目，应先确认具体课题。

客户端未按预期选择技能时，可用下表显式指定入口。只读示例中的 `demo` 需替换为已有项目名。

| 客户端 | 启动研究 | 只读核查 |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `$crypto-scholar 研究格基门限签名` | `$crypto-verify 仅检查 demo 项目完整性` |
| [Antigravity](https://antigravity.google/docs/skills/) | `使用 crypto-scholar 研究格基门限签名` | `使用 crypto-verify 仅检查 demo 项目完整性` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `/crypto-scholar 研究格基门限签名` | `/crypto-verify 仅检查 demo 项目完整性` |

三端共用[分流规则](../AGENTS.md)、[主控技能](../.agents/skills/crypto-scholar/SKILL.md)、[只读技能](../.agents/skills/crypto-verify/SKILL.md)和[角色提示词](../prompts/)。Codex 和 Antigravity 从仓库根目录读取项目指令。Claude Code 通过 [CLAUDE.md](../CLAUDE.md) 导入同一份指令，通过 `.claude/skills/<名称>` 的相对目录符号链接访问 `.agents/skills/<名称>`。请保留两个隐藏目录及完整仓库结构。

## 独立验证与外部模型调用

- **原生子代理**：[Codex 子代理说明](https://learn.chatgpt.com/docs/agent-configuration/subagents)介绍在聊天中明确要求委派；[Antigravity 子代理说明](https://antigravity.google/docs/subagents/)解释独立会话与工作区选项；其他支持隔离原生子代理的客户端（如 Claude Code、Cursor 等）同理。以当前账号、可用能力和实际上下文为准。需要独立复核时显式请求子代理，并确认**不继承作者对话**。仅改变角色称谓不构成隔离。
- **用户授权的外部模型 API / CLI**：宿主 Agent 自身底层对接任意模型 API（如 DeepSeek、Anthropic、OpenAI 兼容接口或本地模型）完全不受限制。此外，若**用户明确授权**，协调器也可以通过用户指定的外部模型 API 或模型 CLI 执行独立审查或跨模型复核（有助于降低同源模型的共同偏差），但必须严格遵守两项约束：仅传递经 `pack` 剥离后的最小任务包、不超出用户允许外传的材料范围，并照常记录实际模型与隔离凭据。**未经用户明确授权**，Agent 禁止自行调用外部模型 API/CLI 或外传未公开草稿。
- **无隔离子代理时的降级方案**：在同一客户端新开干净会话，附待审材料和对应专项提示词。可用下面的交接语：

```text
你是独立复核者。仅读取我指定的任务包及其证据，不读取作者自评或其他审查意见。
按指定角色提示词独立给出结论、逐项依据、缺失材料和任务版本。
不得修改原稿、批准自己的工作或代替协调器更新状态。只返回报告。
```

隔离审查时只交付任务包。`verify` 也可能返回交接备注，`status` 和 `STATE.md` 还可能包含其他评审意见，均由协调器留存；协调器通过 `python3 -B tools/harness.py plan 项目名` 获取下一步调度计划，并通过 `python3 -B tools/harness.py pack 项目名 --role 角色 ...`生成不含交接备注和禁用文件的干净任务包。将报告交回原会话时，先核对版本和隔离情况，无法确认独立性的报告只计自检。

## 常见限制

| 限制 | 处理 |
|---|---|
| 不能读取本地目录 | 先粘贴总提示词，再附该阶段专项提示词、规则与输入材料，禁用依赖未提供资料的动作 |
| 无写权限 | 用模板输出完整交接包，说明未落盘 |
| 无法检索或只有摘要 | 登记缺失来源和疑点，不能宣称查新完成 |
| 工具或依赖不可用 | 记录未完成的计算及其影响，可继续无关推导 |
| 配额或上下文将尽 | 优先保存最近证据、未完步骤和检查点。恢复后不重跑已完成步骤 |

## 排查技能发现问题

1. 打开包含 `tools/` 和 `prompts/` 的仓库根目录，重新建立会话。Claude Code 可输入 `/crypto-` 查看两个候选命令。2026-12-17 在 2.1.267 常规会话中确认两项均可见，同版本 `--bare` 会话未列出它们。
2. 在根目录运行以下离线检查。预期输出 `OK`，表示共享指令入口、技能名称、符号链接和相对引用通过检查。Claude Code 可用 `/memory` 确认导入了 `AGENTS.md`。自然语言能否触发、能否检索和隔离审查还需分别确认。

```sh
python3 -B -m unittest discover -s tests -p test_skill_entries.py -v
```

3. 若链接被检出成文本文件，请在支持符号链接的环境重新检出。临时可要求客户端“读取 `.agents/skills/crypto-verify/SKILL.md` 并按其中协议执行只读检查”。主控使用 `.agents/skills/crypto-scholar/SKILL.md`。

## 跨端交接

无需在客户端之间传递密钥。先停止原端写入，在新端说“使用 `crypto-verify` 核对 `demo` 的状态与 `plan`，暂不推进”。核对[研究检查点](project-state.md)后，若要继续，明确指定主控技能与项目名。历史提示中的旧主控名改用 `crypto-scholar`，不要改写冻结的文档或重建项目。

契约 4 的客户端应保留任务回执、声明依赖和独立复核上下文，按[本地验收说明](../benchmarks/release-v1/README.md)分开核对可自动检查的规则与人工责任。无系统级隔离时只传递允许的副本，禁止把完整项目目录交给盲审者。
