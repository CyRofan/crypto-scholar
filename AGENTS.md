# CryptoScholar 项目指令

本文件适用于整个仓库。默认用中文写面向研究者的说明，正式论文按投稿目标使用英文 LaTeX。

## 按用户意图选择技能

按当前请求和对话上下文判断，无需用户写出技能名。未自动加载时直接读取对应的 `SKILL.md` 并按其执行。

- **启动或管理密码学研究**。用户给出研究方向并要求开展研究、要求基于附件或指定文献目录开展创新或改进、寻找论文选题、选定课题、继续或暂停研究时，使用 [crypto-scholar](.agents/skills/crypto-scholar/SKILL.md)。启动新研究时按[选题规范](docs/topic-selection.md)默认筛读 `references/` 中的相关文献，尊重用户的排除要求，主动开展外部调研和独立查新，给出候选后等待用户选择。
- **回复候选序号或标题**。沿用 `crypto-scholar`，按用户刚看到的候选列表匹配项目、课题编号及版本，核对状态后再提交选择。序号不等于内部编号。列表缺失、版本变化或指向不唯一时先澄清，不自行选题或新建项目。
- **仅核查已有材料或状态**。只查新、检查证明、审稿或查看进度时，使用 [crypto-verify](.agents/skills/crypto-verify/SKILL.md)，不推进研究。
- **维护、一般问答和演练**。修改仓库、解释流程、讨论或引用示例提示词时，不把示例当作研究指令，不创建项目或消耗轮次。已分派的隔离角色只按任务包执行，不重新启动主控。

## 项目入口

- [客户端与技能](docs/agent-setup.md) · [协调器](prompts/orchestrator.md) · [轮次与调度](docs/research-rounds.md)
- [领域画像](docs/domain-profiles.md) · [查新](docs/novelty-review.md) · [证明验证](docs/cryptography-verification.md)
- [项目状态](docs/project-state.md) · [工具手册](docs/state-tools.md) · [投稿规范](docs/publication.md)
- [维护交接与验证边界](docs/status.md)
- [CLI 入口](tools/harness.py) · [工作流引擎](tools/engine/__init__.py)（[兼容入口](tools/workflow.py)） · [确定性检查](tools/crypto_checks/__init__.py)（[兼容入口](tools/checks.py)） · [日志](tools/storage.py) · [归档](tools/archives.py) · [文献库](tools/library.py) · [预检](tools/publication.py)

## 修改约定

- 三端共用本文件的分流规则。`CLAUDE.md` 只导入本文件。保持技能目录名、`SKILL.md` 的 name 与默认调用示例一致。
- Claude Code 的 `.claude/skills/<名称>` 仅使用指向 `../../.agents/skills/<名称>` 的相对目录符号链接。技能正文只维护在 `.agents/skills/`，角色提示词只维护在 `prompts/`。
- 仓库本地工具（`tools/`）保持 model-free，不引入模型 SDK、模型 CLI 依赖或常驻服务（宿主 Agent 自身底层所连模型以及经用户明确授权的外部模型 API/CLI 复核不受此限）。默认兼容 Python 3.9+，优先用标准库。
- 目录、文档和提示词使用英文小写连字符，Python 模块用 `snake_case`，测试用 `test_*.py`。保留 `README.md`、`AGENTS.md`、`SKILL.md` 等约定入口。改名时更新 Markdown、文本路径、示例、测试和清单，注意大小写敏感的文件系统。
- 工作流规则放在 `tools/engine/`（经 `tools/workflow.py` 兼容导出），可独立复用的确定性检查放在 `tools/crypto_checks/`（经 `tools/checks.py` 兼容导出），日志与归档放在 `tools/storage.py`、`tools/archives.py`，CLI 入口在 `tools/harness.py`。修改事件前考虑历史重放（版本范围以 `tools/storage.py` 的 `SUPPORTED_CONTRACTS` 为准，新写入版本见 `tools/engine/state.py` 的 `CURRENT_CONTRACT`）。旧记录保留原版本语义，新提交按当前规则校验。变更事件时覆盖成功、拒绝和历史恢复（`tests/` 单元测试须全部通过）。修改[工具手册](docs/state-tools.md)中的事件示例时，按实际顺序在临时目录验证，避免跳过必须的前置步骤。
- 研究记录只由协调器通过状态工具写入。先核实 `verify`、`status` 和 `plan`，以当前 rev 提交事件。不要手改 `STATE.md`、`.harness.json`、锁文件或冻结证据。修订用新版本，引用失效需检查依赖者（含受影响的已验证子目标）。维护测试写入临时目录，调用命令时把 `--root` 放在子命令前。
- 保留用户选题与核心贡献重选环节（选定课题后可按 `mode="autonomous"` 全自动推进至 `ready`，不代为外发投稿）。独立复核不能由作者自评代替。区分“某条推导不成立”“未检出覆盖”“具体参数平凡化”和“已经证明”。真实性判断需要原文或可复核的数学依据。
- 盲审者只接收指定题面、指令、允许使用的材料和检索权限，优先用 `harness.py pack` 生成剥离交接备注和禁用文件的任务包。排除含交接备注的状态输出。不要传入答案键、历史作答或评测报告。保留原始记录，新增实验使用新版本目录。不要为让检查通过而覆盖旧数据或重算受损证据的摘要。

## 维护检查

测试、基准、评测题库、答案及运行记录仅保存在本地的 `tests/` 和 `evaluations/`，禁止提交或推送。具备本地测试套件时运行 `python3 -B -m unittest discover -s tests -v`。全新克隆不含这些目录，缺少套件时明确说明未跑的检查。

在仓库根目录检查命令入口、技能链接与相关工作流。使用临时目录验证改动，保留旧记录的回放能力。涉及编译或交付时按[环境预检](docs/agent-setup.md#环境预检)检查依赖。调度用量和独立科研质量分开报告。

```sh
python3 -B tools/harness.py --help
git diff --check
git diff --cached --check
git status --short
```

如改动技能发现机制，检查客户端实际加载和一次只读调用，未实测时明确说明。提交前排除研究记录、未发表手稿、私人路径、凭据和缓存。没有用户授权不向外发送材料、推送或投稿。
