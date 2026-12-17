# CryptoScholar

**A Multi-Agent Research Harness for Cryptography**

在任意满足条件的 AI Agent（桌面端、IDE 插件或 CLI，如 Codex、Antigravity、Claude Code、Cursor 等）中组织**任意指定方向**的密码学研究。你可以在提示词中直接指定大方向（如零知识证明、对称密码分析、多方安全计算、后量子密码、全同态加密、实现安全、基础理论等）或更细的子方向（如折叠方案递归开销、Poseidon2 代数分析、格基门限签名、抗量子 PAKE 形式化验证）。宿主 Agent 负责检索、推理和独立复核，本地 Python 工具管理研究方向边界、进度、证据版本和复核记录。你负责指定方向、选择课题、确认核心贡献的变化，以及最终的学术审核与投稿。

项目借鉴 [Cogentic 的多轮探索与独立复核机制](docs/cogentic-design.md)。每个创新点都要检查已有定理的隐含推论、通用转换及跨论文组合。若已有结果覆盖核心贡献，协调器会保留依据，重新提出候选题，等你选择。

## 快速开始

1. 下载或克隆完整仓库，在支持本地文件读写、终端执行和公开检索的 Agent 客户端中打开 `crypto-scholar` 根目录，保留隐藏的 `.agents/`。
2. 准备 Python 3.9 或更高版本。本地状态工具和测试只依赖标准库，不强依赖模型 API Key 或常驻服务；宿主 Agent 底层对接任意模型 API，或在你明确授权下调用外部模型 API/CLI 做跨模型复核均可。真实查新需要客户端能访问公开文献。
3. 在新会话中按名称使用下列 Skill。原生支持 `.agents/skills/` 的客户端（如 Codex、Antigravity）可自动发现；其他客户端（如 Claude Code、Cursor）可建软链接或直接让模型读取相应的 `SKILL.md`。详见[Agent 客户端设置](docs/agent-setup.md)。

| Skill | 使用场景 | 对项目的影响 |
|---|---|---|
| [crypto-scholar](.agents/skills/crypto-scholar/SKILL.md) | 选题、研究、续跑、写作与投稿准备 | 由协调器在 `runs/` 中记录进展 |
| [crypto-verify](.agents/skills/crypto-verify/SKILL.md) | 单独查新、复核证明、核对实验或审稿 | 只读，不消耗研究轮次 |

### 先试一次只读检查

以下例子无需项目记录。

```text
使用 crypto-verify，只核对下面两步非负线性界的组合。
已知 a ≤ 3b + e 和 b ≤ c + d，能否直接推出 a ≤ 3c + e？
请用 bound 复算，说明缺失项，不创建或修改研究项目。
```

正确组合得到 `a ≤ 3c + 3d + e`。要得到更强的结论，还需说明如何消去 `3d`。

### 启动真实选题（指定大方向或更细方向）

将下面的文本发给 Agent，按需要替换第一行的大方向或细分方向。

```text
使用 crypto-scholar 启动选题，研究方向：零知识证明与可验证计算，进一步聚焦基于折叠方案（folding schemes）的多实例递归证明开销。
聚焦理论构造与紧致可靠性分析，排除纯 GPU 工程优化。
允许检索公开文献、在本项目内记录研究范围与进度并调用原生子代理独立复核。
检查直接重复、隐含推论、通用转换及多篇论文组合。
推荐最多三个稳健题和一个高风险题，注明证据缺口与最快否定检验。
返回项目名、已登记的研究范围和候选版本，等待我选择。
```

你也可以只给大方向，或换成其他任意细分方向，例如：

- **大方向示例**：`使用 crypto-scholar 启动对称密码分析方向选题……` / `使用 crypto-scholar 启动多方安全计算（MPC）方向选题……` / `使用 crypto-scholar 启动后量子公钥密码方向选题……`
- **更细方向示例**：`使用 crypto-scholar 启动选题，方向：格基公钥密码，聚焦非零解密错误下 KEM 的 QROM 紧致归约……` / `使用 crypto-scholar 启动选题，方向：对称密码，聚焦 Poseidon2/Anemoi 等 ZK 友好哈希的代数分析……` / `使用 crypto-scholar 启动选题，方向：同源密码，聚焦 SQIsign 类签名的安全归约与参数优化……`

协调器会把你的方向与边界通过 `scope` 事件写入项目状态，并按[领域画像手册](docs/domain-profiles.md)自动为各独立子代理匹配验证规范、细分必查项与只读数值工具（`bound`、`crypto`、`lattice`）。首次启动后，核对返回的项目名、研究范围、带版本的课题编号和 `runs/<项目名>/STATE.md`。有合格候选时应显示“待选择”，第 1 批已用 0 轮。若全部被排除，应收到排除理由，阶段仍为“发现”。

## 管理一次研究

用实际项目名和版本号替换示例中的 `demo` 和 `T02@1`。

| 操作 | Agent 对话示例 |
|---|---|
| 调整方向 | 使用 crypto-scholar，把 demo 的研究方向收窄到折叠方案递归验证，重新扫描并给出候选。 |
| 确认课题 | 使用 crypto-scholar，选择 demo 的 T02@1，按均衡模式研究并独立复核。 |
| 检查进度 | 使用 crypto-verify，检查 demo 的状态与证据完整性，列出阻塞项。 |
| 中断后继续 | 使用 crypto-scholar，核对 demo 检查点，继续本批未完成的步骤。 |
| 复查贡献 | 使用 crypto-verify，只检查 demo 的 C02@1 是否被通用转换覆盖。 |

默认每批最多 **3 轮**，每轮最多 **2 条路线**。相同查新疑点只能限时探索一轮。遇到重大未决问题时暂停相应结论。当前会话关闭后不会在后台继续调度模型。

`runs/` 默认不进 Git，重新克隆不会带回研究进度。换端或备份时按照[恢复次序](docs/project-state.md)处理。查看状态不会自动开始下一轮。

## 目录与阅读顺序

| 位置 | 内容 |
|---|---|
| [docs/](docs/README.md) | 架构、选题评分、查新、通用验证与领域画像、复核、状态和投稿规范 |
| [prompts/](prompts/orchestrator.md) | 协调器与按任务加载的角色提示词 |
| [templates/](templates/README.md) | 选题、推导、实验、证据与评审模板 |
| [tools/](tools/) | 本地状态工具、工作流和确定性检查 |
| [examples/](examples/research-workflow/README.md) | 可直接交给 Agent 的手工验收案例 |
| [benchmarks/](benchmarks/lattice-novelty-v1/README.md) | 格密码基线评测：论文查新（`lattice-novelty-v1`）与[证明漏洞检出](benchmarks/lattice-proof-v1/README.md)盲测套件、原始回答与评分程序 |
| [tests/](tests/) | 离线回归测试，研究记录只写入临时目录 |

## 本地验证与迭代

在仓库根目录运行以下命令。

```sh
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/lattice-novelty-v1/score.py
python3 -B benchmarks/lattice-proof-v1/score.py
```

第一条命令检查程序、状态机和文档示例。第二条命令复算已保存的查新盲测回答，第三条命令核对证明漏洞检出盲测套件，三者均不发起新检索。新一轮查新测试请先读[隔离与复算说明](benchmarks/lattice-novelty-v1/reproduction.md)，证明漏洞盲测见[证明漏洞检出套件](benchmarks/lattice-proof-v1/README.md)。维护规则见 [AGENTS.md](AGENTS.md)。

工具检查文件一致性、依赖关系和已声明的条件。数学证明的有效性、文献检索是否充分，以及投稿政策是否允许当前的 AI 参与方式，都需要另行核查。系统不代为投稿。
