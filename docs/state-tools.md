# 状态与验证工具

两个 Skill 共用这套本地工具。日常使用可直接在[宿主 Agent](agent-setup.md)中下达任务。本文供协调器和维护者在仓库根目录操作，命令示例使用 POSIX shell。

## 先检查，再写入

已有项目先用前四条命令核对状态。后三条分别需要已提交的 A 路线草稿、已登记的稿件和实际存在的形式化文件，按阶段选用。把 `demo` 换成 `list` 返回的项目名。

```sh
python3 -B tools/harness.py list
python3 -B tools/harness.py verify demo
python3 -B tools/harness.py status demo
python3 -B tools/harness.py plan demo
python3 -B tools/harness.py pack demo --role proof --route A
python3 -B tools/harness.py audit-manuscript demo --id M01@1
python3 -B tools/harness.py formal --project demo --file proofs/thm.lean
```

新建时才运行 `python3 -B tools/harness.py init demo`。成功时 `phase` 为“发现”，`rev=0`。已有目录不会被覆盖。

- 以 `demo` 为例，项目目录默认为 `runs/demo/`。首字符用字母、数字或下划线，可含中文、点和连字符，最长 96 个字符，末尾不能是点。指定其他父目录时把 `--root 父目录` 放在子命令之前，每次保持一致。计划中的 `pack_cmd` 和审计命令按默认目录生成，使用自定义父目录时执行前也要补上 `--root`。旧的纯 Markdown 项目需先核对原始证据，不能直接当作已登记项目。
- 连续推进时给原 `apply` 命令追加 `--plan`，成功后仅返回同一写锁内的下一步计划与 `evidence` 数量，省去一次独立查询。旧查新记录缺项时返回含 `legacy_coverage` 的原回执，写入已完成，先核查再继续。保持恢复、结束及异常时的独立检查。
- `verify` 只读重放日志，检查事件、依赖、文件 SHA-256 与 STATE 视图。`ok=true` 表示记录一致。`status` 还返回完整状态。`plan` 返回机器可读的下一步确定性调度计划（含 `stage`、`autonomous_continue`、`human_input_required`、`parallelizable` 和具体 `pack` 命令），供全自动闭环连续推进。
- 状态输出可能含交接备注、评审、提议和材料路径。协调器留存完整输出，盲审只交付对应的 `pack` 包。用 `python3 -B tools/harness.py pack --help` 查询角色和参数。四个 `--referee-role` 取值为 `correctness`、`novelty`、`fit`、`writing`。隔离和任务重试见[轮次协议](research-rounds.md)。
- `apply demo --at N` 从标准输入或 `--input 路径` 接受单个 JSON 对象或非空数组。N 是当前 rev。整批校验后才写入，每个新增事件使 rev 增加 1。幂等重试以返回的 rev 为准。禁止编造用户选择、补证或继续授权。
- 日志与 `STATE.md` 分两次写入。命令被中断时，先复查 rev 和已完成步骤，避免重复提交。仅视图有误时用 `python3 -B tools/harness.py sync demo --at N` 重建，原有差异视图会另存备份。日志或证据异常按[恢复流程](project-state.md)处理。
- `file`、`pdf`、`manuscript.source`、`briefs` 和 `raw` 数组中的文件名均相对于**研究项目目录**。`paths[].source` 填来源编号（如 `S01@1`）。先保存证据再登记。文件须非空，路径不能含隐藏分量、上级跳转、符号链接，也不能指向根目录的 `STATE.md`。Markdown 不能残留模板占位符，JSON 须格式合法且无重复键。
- 发生冲突、检查失败或输出中断，先重新读取状态。退出码 0 表示命令执行成功（仍需看业务判定），1 表示检查发现不一致，2 表示输入、流程或 I/O 错误。不得通过直接改日志绕过。写入工具只由协调器使用。

## 文献输入

### 发现和筛选

在仓库根目录执行命令。`references/` 相对于当前工作目录，`--root` 只指定研究项目父目录。下列命令按场景选用，两个初始化示例不能对同名项目重复执行。

| 场景 | 命令 | 检查结果 |
|---|---|---|
| 默认新建 | `python3 -B tools/harness.py init demo` | 检查默认目录第一层。目录不存在或为空时省略 `reference_discovery` |
| 用户排除默认目录 | `python3 -B tools/harness.py init demo --no-default-references` | 不访问默认目录，仍可单独登记允许的附件 |
| 只查看当前候选 | `python3 -B tools/harness.py references` | 直接返回清单，不创建或更新项目。用户排除目录时不要运行 |

`reference_discovery` 仅供协调器查看。工具按文件类型和内容摘要初筛，`candidates` 是候选路径，`duplicates` 将重复路径映射到首份文件，`skipped` 列出跳过项。候选清单不写入项目日志，发现后仍为 `rev=0`。文件通过初检不代表已读懂正文。

宿主协调器按[选题规范](topic-selection.md)阅读并判断相关性，合并附件，在单个 `scope` 事件中逐个传入选中的文件。没有相关文献时省略 `--reference`。直接传入目录会尝试登记其中所有支持的文件，跳过了相关性筛选。公开检索与独立查新继续按[查新规范](novelty-review.md)执行。

### 登记与复核

以下命令替代下节的首次 `scope` 提交。假设新项目 rev 为 0，筛选出的文献和另一个附件均已存在，`scope.json` 为下节所示的单个研究范围事件，内容应按用户实际要求填写。

```sh
python3 -B tools/harness.py apply demo --at 0 --plan --reference references/paper.md --reference attachments/extra.pdf --input scope.json
```

- 后续步骤按返回的 rev 和实际来源编号调整，避免重复登记或套用下节示例编号。
- 路径相对于当前工作目录。附件若不在工作区，先将用户允许使用的原件保存到 `references/` 下单独的子目录，显式指定文件。仅能看到文本时可保存准确标注范围的文本摘录，不能冒充原件。不可访问时说明缺失，不伪造导入。
- 每个目录只读取第一层普通文件。支持快照格式 `.pdf .docx .tex .bib .md .txt .html .htm .epub .rtf`。隐藏文件、链接、子目录、不支持的扩展名等列入 `skipped`。显式导入时，指定项不可用、目录没有可登记文献或证据校验失败时不提交。工具校验文件和摘要，正文解析、OCR 与题录追踪由宿主完成。
- 按 SHA-256 复用有效 S 来源，只有撤回记录的相同内容不会自动重新登记，新文献复制到项目 `sources/`，逐份登记 S 后写入 `scope.references`。登记回执的 `references` 是来源编号，`skipped` 仅涵盖本次显式导入。示例中若两份文件内容不同且均为新来源，两个 S 事件与一个 `scope` 事件使 rev 从 0 变为 3。导入在项目内用硬链接发布已校验的临时副本，文件系统需支持硬链接。恢复时无需外部原件。修改外部原件不会同步更新快照，重新登记变更内容会使用新来源编号。若仅引用已登记来源，可在 `scope` 中直接给出非空的 `references` 编号数组，不能与参数同时使用。
- 选题和查新包只提供符合条件的公开来源。单稿、反例和横向复核包通过 `context.dependency_files` 提供草稿声明的依赖，必要前提已撤回时拒绝派发。详见[任务与隔离](research-rounds.md#任务与隔离)。
- 仓库根目录的 `references/` 和 `runs/` 已加入 Git 忽略规则。自定义目录（包括示例中的 `attachments/`）和 `scope.json` 未自动忽略，勿提交私人文献或未公开研究要求。

## 选题、签发与结算

下面以新建的 demo 为例，展示从登记研究方向 `scope`、登记来源、候选表、用户选题、主控指定运行模式、拆解子目标、独立路线简报到审计的事件顺序。先创建实际证据文件，不能用示例占位内容充当审查或授权。每个 JSONL 代码块中，一行代表一个事件，逐条交给 `apply` 并使用最新 rev。`--input` 接受单个 JSON 对象或数组，不直接接受多行 JSONL。

```sh
python3 -B tools/harness.py apply demo --at 0 <<'JSON'
{"op":"scope","domain":"后量子公钥密码","focus":"非零解密错误下的 KEM 紧致归约","profiles":["public-key","lattice"],"constraints":"聚焦理论归约与精确误差界，不做纯硬件实现","checklists":["核对拒绝语义与重加密条件","核对 ROM/QROM 查询计数"],"user":"研究后量子 KEM 在非零解密错误下的紧致归约"}
JSON
python3 -B tools/harness.py apply demo --at 1 <<'JSON'
{"op":"register","id":"S01@1","file":"sources/S01-v1.md","deps":[],"location":"原文 URL、修订日期、页码与定理号"}
JSON
python3 -B tools/harness.py apply demo --at 2 <<'JSON'
{"op":"topic_draft","id":"T01@1","title":"同一安全游戏下改进损失","file":"topics/T01-v1.md","author":"scout","perspective":"problem"}
{"op":"significance","target":"T01@1","confidence":"medium","report":{"file":"value.md","context":"reader-value","independent":true}}
{"op":"offer","topics":[{"id":"T01@1","title":"同一安全游戏下改进损失","scores":[4,4,3,5,3,4],"novelty":"clear","risk":false,"test":"代入最强界","stop":"已被通用变换覆盖","file":"topics/T01-v1.md","audit":{"file":"novelty/T01-v1.md","context":"novelty-0","independent":true},"scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}]}
JSON
```

`scope` 事件用于锁定大方向（`domain`，必填）及可选的更细方向（`focus`）、[领域画像](domain-profiles.md)（`profiles`）、约束（`constraints`）、专项必查项（`checklists`）与用户原话（`user`，必填）。`offer` 后停在“待选择”等用户拍板。收到用户选定后，提交 `select`；**推荐传 `"mode":"autonomous"`**（默认 `max_rounds=12`、`max_routes=4`、`max_revisions=5`，均可按需覆盖；省略 `mode` 时保持历史兼容的 `"supervised"`，即 3 轮、2 路线、2 次返修）。

```jsonl
{"op":"select","topic":"T01@1","user":"用户实际选题原话","commitment":"固定游戏 G 和基线 B，改善查询损失","core_goals":{"G01":"证明单查询重编程引理"},"target":"暂定 PKC","mode":"autonomous"}
{"op":"subgoal","id":"G01","title":"证明单查询重编程引理","status":"open"}
{"op":"issue","id":"Q01","detail":"新发现的修订版是否已经处理非零错误"}
{"op":"begin","routes":{"A":"C01@1","B":"C02@1"},"briefs":{"A":"rounds/R001/brief-A.md","B":"rounds/R001/brief-B.md"}}
{"op":"step","step":"A.draft","file":"rounds/R001/A.md","context":"author-a"}
{"op":"step","step":"A.proof","file":"rounds/R001/A-proof.md","context":"proof-a","independent":true,"pass":true}
{"op":"step","step":"A.adversary","file":"rounds/R001/A-counter.md","context":"counter-a","independent":true,"pass":true}
```

- 选中 `unknown` 课题时在 `select` 中附 `"question":"Q01"` 自动登记，勿再 `issue`。
- `begin` 的 `routes` 须为 `A..D`（受 `max_routes` 限制）的非空前缀，例如 `{"A":...}`、`{"A":...,"B":...}`、`{"A":...,"B":...,"C":...}` 或 4 条并行路线。可选附带 `briefs` 冻结由独立历史摘要员生成的各路线简报（不同路线不能共用同一简报文件）。
- 草稿步骤可附 `deps`（非空有效 S/L/X 版本列表）与确定性复算摘要 `precheck`（含 `tool`、`ok` 及可选 `mode`/`vacuous`/`bottleneck_hop`/`issues`）。登记 C 时，主张的直接依赖与查新来源合起来须覆盖 `deps`。审核包的阅读顺序见[轮次协议](research-rounds.md)。
- 某条路线在 `draft` 阶段确认走不通时，可附 `"status":"dead_end"` 跳过该路线的验证；单稿验证 `*.proof` 发现不可修复致命漏洞时，可附 `"pass":false,"fatal":true` 短路跳过该路线的 `adversary`。若本轮所有路线均未通过 `proof`+`adversary`（零存活），状态机自动跳过 `cross` 直达结算。`cross` 支持按存活候选路线逐条给出 `"verdicts":{"A":true}`（或全部相同时简写 `"pass":true/false`）。

```jsonl
{"op":"step","step":"B.draft","file":"rounds/R001/B.md","context":"author-b"}
{"op":"step","step":"B.proof","file":"rounds/R001/B-proof.md","context":"proof-b","independent":true,"pass":true}
{"op":"step","step":"B.adversary","file":"rounds/R001/B-counter.md","context":"counter-b","independent":true,"pass":true}
{"op":"step","step":"cross","file":"rounds/R001/cross.md","context":"cross-1","independent":true,"verdicts":{"A":true,"B":true}}
{"op":"resolve","id":"Q01","file":"novelty/Q01-resolution.md","context":"novelty-q1","independent":true}
{"op":"close","file":"rounds/R001/record.md","progress":true,"failure_modes":["adaptive-query"],"prover_directives":["所有归约草稿必须附游戏跳表与 λ=128 具体代入检验"],"verifier_directives":["使用 crypto game_hop 复算并核对具体界是否平凡化"]}
```

- `close` 可选附带 `failure_modes`（自动累计跨轮 `failure_ledger`）、`prover_directives`、`verifier_directives` 和 `replace_directives`（每类指令默认收敛至最多 8 条）；也可随时在研究或暂停阶段用独立 `adapt` 事件增补或替换过程级指令：
  `{"op":"adapt","prover":["..."],"verifier":["..."],"replace":false,"file":"rounds/R001/advisor.md"}`。
- 登记 `L`/`C` 节点时，可选附一句话 `summary`（供确定性 `ledger_cards` 使用）和结构化 `crypto_contract`（含 `model`、`assumptions`、`security_notion`、`bound_type` 及可选 `target_bits`/`vacuous_checked`），由工具在入账时自动拦截安全模型降级与假设漏报；`S`/`X` 亦可附 `summary`。
- `subgoal` 用于维护证明子目标 DAG：`status` 限 `open`、`verified`、`blocked`、`superseded`，支持可选 `parent`（自动防循环）、`depends_on`（其他 `G` 编号或已登记节点）与 `note`；仅当提供有效非撤回的 `L`/`C`/`X` 或文献核验 `S` 节点作为 `evidence` 并附 `locator` 时才允许标记 `verified`。若该证据节点后续被 `withdraw`，对应子目标会自动重开为 `open`。
- 连续两轮无进展时下一次 `begin` 须附 `diagnosis` 与 `test`。达到 `max_rounds` 安全上限后，仅用户明确继续时发 `{"op":"new-batch","user":"实际原话"}`；材料齐备时可直接写作，无需新批次。

## 登记证据与撤回

```jsonl
{"op":"register","id":"L01@1","file":"proofs/L01-v1.md","deps":["S01@1"],"author":"author-a","from_round":"R001","from_route":"A","verification":{"file":"reviews/L01-v1.md","context":"isolated-1","independent":true}}
{"op":"subgoal","id":"G01","title":"证明单查询重编程引理","status":"verified","evidence":"L01@1","locator":"引理 1 证明"}
{"op":"register","id":"D01@1","file":"dead-ends/D01-v1.md","deps":["S01@1"],"round":"R001","route":"B","category":"method_failed","summary":"直接混合在自适应查询下引入线性损失","reopen_if":"找到无需独立性假设的新混合论证","modes":["adaptive-query"]}
{"op":"register","id":"X01@1","file":"experiments/X01/report.md","raw":["experiments/X01/data.csv"],"deps":[],"author":"experimenter","reproduction":{"file":"experiments/X01/replay.md","context":"reproducer","independent":true}}
{"op":"register","id":"C01@1","file":"rounds/R001/A.md","deps":["L01@1"],"round":"R001","route":"A","performance":false,"novelty":{"claim":"C01@1","file":"novelty/C01-v1.md","context":"novelty-c1","independent":true,"decision":"clear","sources":["S01@1"],"layers":{"direct":"原文定位与差异","specialization":"参数代入","transform":"通用转换前提","composition":"组合链断点","residual":"剩余价值"},"scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}}
```

发现来源勘误时提交 `{"op":"withdraw","id":"S01@1","reason":"勘误新增前提 P，旧证明未满足"}`。下游 `L`/`C`/`X`/`M` 会暂停引用，依赖这些节点的 `verified` 子目标也会自动回退为 `open`；若影响当前写作或已审稿件，自动回到研究阶段。

## 查新证据字段

单独 `rank` 可作预评分。正式 `offer` 的 `clear` 题和新登记的 `C` 主张都需要 `scope` 和非空 `paths`。判定优先级与 `check_paths` 一致：任一路径为 `full` 则总体须为 `covered`；无 `full` 有 `part` 则为 `partial`（兼有 `open` 可 `unknown`）；仅有 `open`/`blocked` 则为 `unknown`；全部 `blocked` 且附独立检索边界 `scope` 方可放行 `clear`。路径中可选填 `bound` 对象做精确系数检验。

## 从主张到待作者审核

本页事件示例的最后一段走内部报告路径。外投时按[投稿规范](publication.md)补齐目标和政策信息。请使用实际审查记录。

```jsonl
{"op":"significance","target":"C01@1","confidence":"medium","report":{"file":"claim-value.md","context":"claim-value","independent":true}}
{"op":"venue_lock","claims":["C01@1"],"version":"v1","policy":{"kind":"internal","identity":"Internal report","stage":"draft","track":"research","deadline":"rolling","rules":{"fallback":"无已核外部目标"},"pages":12,"class":"article","sections":[],"anonymous":true},"file":"venue/target-v1.md","template":"venue/template.md","candidates":"venue/options.md","author":"analyst","report":{"file":"venue/check.md","independent":true,"context":"policy"}}
{"op":"outline","version":"o1","venue":"v1","author":"designer","file":"outline.md","analysis":"style.md","notation":"notation.md","sections":[{"title":"Introduction","pages":2,"claims":["C01@1"],"required":true,"rules":["fallback"]}]}
{"op":"outline_review","version":"o1","approved":true,"report":{"file":"outline-review.md","independent":true,"context":"reader"}}
{"op":"write","outline":"o1","venue":"v1","claims":["C01@1"],"target":"Internal report","file":"venue/target-v1.md"}
{"op":"preflight","edits":"edits.md","id":"M01@1","author":"writer","editor":"editor","pdf":"paper/v1/main.pdf","source":"paper/v1/main.tex","log":"paper/v1/main.log","mapping":"paper/v1/claims.json","visual":{"file":"visual.md","context":"viewer","independent":true}}
{"op":"manuscript","id":"M01@1","author":"writer","pdf":"paper/v1/main.pdf","source":"paper/v1/main.tex"}
{"op":"review","id":"M01@1","role":"correctness","cleared":true,"report":{"file":"reviews/v1/correctness.md","context":"referee-1","independent":true}}
{"op":"review","id":"M01@1","role":"novelty","cleared":true,"report":{"file":"reviews/v1/novelty.md","context":"referee-2","independent":true}}
{"op":"review","id":"M01@1","role":"fit","cleared":true,"report":{"file":"reviews/v1/fit.md","context":"referee-3","independent":true}}
{"op":"review","id":"M01@1","role":"writing","cleared":true,"report":{"file":"reviews/v1/writing.md","context":"referee-4","independent":true}}
{"op":"finish","summary":"summary.md","responses":"responses.md","policy_review":"policy.md","disclosure":"ai.md","assessment":{"technical":"条件证明","novelty":"限检索范围","experiments":"未部署","formal":"无","risks":["参数待核"]},"id":"M01@1","checks":{"novelty":true,"policy":true,"disclosure":true,"anonymous":true,"compiled":true,"citations":true,"reproduction":true,"responses":true,"packages":true},"report":{"file":"reviews/v1/final.md","context":"auditor","independent":true}}
```

冻结后用 `audit-manuscript` 配合 `--id`、`--claims-map` 和实际 `--log` 做专项扫描。仅在传入主张表时检查标签与核心主张的映射覆盖。未放行的 `review` 附 `issues`，逐项记录 `id`、`location`、`severity`（major 或 minor）和 `resolution`。正确性或创新性问题按研究缺口处理。

| 操作 | 事件示例与约束 |
|---|---|
| 交接 | `{"op":"note","text":"客户端、环境、已完成事项、缺失材料和下一步"}` |
| 过程适配 | `{"op":"adapt","prover":["..."],"verifier":["..."]}`，可选 `replace` 与 `file` |
| 子目标 | 开放项先登记编号、标题、状态。验证、替代和排除字段见[项目状态](project-state.md) |
| 暂停和恢复 | `{"op":"pause","reason":"待独立复核"}` 与 `{"op":"resume"}` |
| 纯文字返修 | `{"op":"revise","reason":"解释优势界"}`，上限为 `config.max_revisions`（全自动默认 5 次，分批默认 2 次） |
| 返回研究 | `{"op":"reopen","reason":"新增技术缺口"}`，失效节点先 `withdraw` |
| 重新选题 | `{"op":"reselect","reason":"核心已被覆盖"}`，返回发现阶段并等待用户重选 |
| 终止 | `{"op":"end","reason":"实际原因"}`，终止后仅允许撤回旧节点 |

## 路线预检

在签发多条探索路线前运行 `screen`。输入由协调器按已有提案整理，未形成游戏链时省略 `probe`。最多四条，编号仅用于本次比较。

```sh
python3 -B tools/harness.py screen <<'JSON'
{"routes":[{"id":"A","goal":"G01","model":"ROM","assumptions":"PRF","method":"hybrid","test":"检查查询损失"},{"id":"B","goal":"G01","model":"QROM","assumptions":"PRF","method":"hybrid","test":"检查查询损失"}]}
JSON
```

`explore` 可进入规划，`merge` 指向字段完全相同的首项，`inspect` 要求先检查参数问题。可附完整的 `probe` 对象，格式同下方 `game_sweep`。共用预检时按 `probe_owner` 读取首项中的失败原因。命令成功仅表示比较完成。协调器核实后按 A 起连续编号签发，勿将独立审查任务传入此命令。

## 只读确定性验证命令

### 1. 归约系数与资源预算（`bound`）

```sh
python3 -B tools/harness.py bound <<'JSON'
{"chain":[{"from":"a(t)","to":"b(t+2)","scale":3,"terms":{"epsilon":1}},{"from":"b(t+2)","to":"c(2t+4)","scale":1,"terms":{"delta":1}}],"goal":{"c(2t+4)":3,"epsilon":1}}
JSON
python3 -B tools/harness.py bound <<'JSON'
{"root":"Adv_CCA","steps":[{"from":"Adv_CCA","terms":{"Adv_OW":"2*q_H","Adv_MAC":1,"delta":"q_H + 1"},"cost":{"t":"q_H","q_H":1}},{"from":"Adv_OW","terms":{"Adv_LWE":1,"eps":1},"cost":{"t":"q_D"}}],"goal":{"Adv_LWE":"2*q_H","Adv_MAC":1,"delta":"q_H + 1","eps":"2*q_H"},"resources":{"initial":{"t":"t_A","q_H":"q_A"},"budget":{"t":"t_A + q_H + q_D","q_H":"q_A + 1"}}}
JSON
```

### 2. 跨方向密码学参数、Rényi 散度、游戏跳转与专项分析（`crypto`）

`crypto` 支持 9 种模式：`field_group`、`birthday`、`soundness`、`renyi`、`game_hop`、`game_sweep`、`folding`、`symmetric_attack` 和 `threshold`。

```sh
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"field_group","modulus":18446744069414584321,"two_adicity":32,"require_prime":true}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"birthday","domain_bits":256,"queries":"2^64","target_bits":128,"sponge_capacity_bits":256}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"soundness","components":[{"name":"sumcheck","degree":3,"field_size":"2^128","multiplier":20},{"name":"fri_query","probability":"1/2","repetitions":128}],"fiat_shamir_queries":"2^32","target_bits":80}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"renyi","order":16,"samples":"2^20","gaussian_shift":{"shift_norm":1,"sigma":1024},"base_bits":128,"target_bits":100}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"game_hop","games":[{"from":"G0","to":"G1","kind":"identical_until_bad","bad_event":"hash_collision","delta":"q_H^2 / 2^256","cost":{"t":"q_H"}},{"from":"G1","to":"G2","kind":"qrom_o2h","o2h_variant":"semi_classical","queries":"q_H","extract_bound":"eps_ow"},{"from":"G2","to":"G3","kind":"renyi","renyi_order":16,"renyi_log2":0.0001,"samples":"2^10"},{"from":"G3","to":"G4","kind":"computational","assumption":"MLWE","delta":"eps_mlwe"}],"final_advantage":0,"substitutions":{"q_H":"2^40","eps_ow":"2^-260","eps_mlwe":"2^-160"},"target_bits":100,"resources":{"initial":{"t":"t_A"},"budget":{"t":"t_A + q_H"}}}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"folding","steps":16,"field_size":"2^128","degree":3,"fiat_shamir_queries":"2^32","target_bits":80}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"symmetric_attack","key_bits":128,"block_bits":128,"time_log2":112,"data_log2":64,"memory_log2":60,"attack_kind":"key_recovery"}
JSON
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"threshold","parties":7,"corruption":2,"threshold":4,"network":"sync","adversary":"active","setting":"information_theoretic"}
JSON
```

- `renyi` 用浮点数估算 $P(E) \le (Q(E) \cdot R_\alpha^Q)^{(\alpha-1)/\alpha}$ 的有效安全比特与损耗；给定 `gaussian_shift` 时还会自动给出最优阶 $\alpha^*$ 与最高有效安全比特参考。
- `game_hop` 校验游戏链连续性（防断裂与循环）、各类型必填依据（`bad_event`、`assumption`、`qrom_o2h`、`renyi`、`forking` 分叉引理重绕损失、`multi_instance` 多实例放大），自尾向首逆向合成符号与具体优势，**自动检测平凡上界（`vacuous: true`）并归因最大瓶颈跳（`bottleneck_hop` 与 `bit_loss_breakdown`）**，同步核验资源预算。
- `folding` 核验 ZK 折叠步数、Schwartz-Zippel 累积误差、Fiat-Shamir 乘子及未分解范数增长界；`symmetric_attack` 拦截时间/数据/内存劣于穷举或超出码本的“伪攻击”；`threshold` 核验门限隐私/活性（$f < t \le n-f$）及同步/异步 MPC 容错界。

多组参数共用一条链时用 `game_sweep`。共享 `games`、可选的 `resources` 与 `final_advantage`。每组独立给出唯一编号、完整代入和目标位数，最多 256 组。

```sh
python3 -B tools/harness.py crypto <<'JSON'
{"mode":"game_sweep","games":[{"from":"G0","to":"G1","kind":"statistical","delta":"q^2 / 2^256"}],"cases":[{"id":"base","substitutions":{"q":"2^32"},"target_bits":128},{"id":"edge","substitutions":{"q":"2^64"},"target_bits":128}]}
JSON
```

任何一组缺代入、超预算、超目标或平凡化，整体退出码为 1，保留各组判断。格式错误退出码为 2。资源预算沿用符号系数比较。结果采用浮点近似，极端指数可能上下溢，临界值须用精确算术独立复核。逐跳明细用单组 `game_hop`。超目标只说明该界不足以支持声明。

### 3. 格密码参数、精确卷积与安全初筛（`lattice`）

`lattice` 支持 6 种模式：`ring_ntt`、`gaussian`、`convolution`、`smoothing`、`rejection_sampling` 和 `core_svp`。

```sh
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"ring_ntt","n":256,"q":3329,"k":3,"ntt":"incomplete","bit_budget":{"pk_poly":3,"pk_bits":12,"seed_bytes":32,"ct_u_poly":3,"ct_u_bits":10,"ct_v_bits":4}}
JSON
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"gaussian","convention":"sigma","value":3.2,"dimension":256,"tail_factor":2}
JSON
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"convolution","distribution":{"type":"cbd","eta":2},"copies":4,"threshold":4,"union_count":256}
JSON
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"smoothing","dimension":512,"epsilon":"2^-64","convention":"sigma","value":4.5}
JSON
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"rejection_sampling","shift_norm":100,"sigma":1200,"max_repetitions":4.0}
JSON
python3 -B tools/harness.py lattice <<'JSON'
{"mode":"core_svp","n":768,"q":3329,"sigma":1.0,"target_bits":128}
JSON
```

### 4. 形式化证明静态占位与公理扫描（`formal`）

支持 `.lean`（Lean 4）、`.ec`（EasyCrypt）、`.cv`/`.ocv`（CryptoVerif）、`.pv`（ProVerif）和 `.spthy`（Tamarin），剥离嵌套注释和字符串后检测 `sorry`/`admit`/`unsafe`/`implemented_by` 占位并列出全部显式 `axiom`/`restriction` 可信基清单：

```sh
python3 -B tools/harness.py formal --project demo --file proofs/main.lean
python3 -B tools/harness.py formal --file path/to/proof.ec --file path/to/protocol.spthy
```

### 5. 数值断言

`numeric` 用 `**` 表示幂，变量用整数或分数字符串。分开核对单位和计量口径。`error` 为左端绝对误差上界，须另证。`transform` 仅支持作用于左侧区间的 `ln`、`exp`。失败或未决退出码为 1。用 `assertion` 绑定编号、已分配的本题主张、公式与非空前提，失败值留档并阻止同版主张。

## 实验复跑与授权

`X.experiment` 含 `script`、`input`、`output`、`environment`、字符串 `seed` 和 `tolerance`。脚本读标准输入，唯一参数是种子。整数 0 表示按字节一致，十进制字符串表示逐项绝对容差。

- `reproduce` 只读复查，不计入证据账本。macOS 上可选 `--restrict-project` 限制原项目读取、写入、联网和派生进程。默认 Python 隔离模式不能代替系统沙箱。
- 用作写作依据或补充材料时，协调器单独提交 `rerun` 事件，只填 `op` 和 `id`。核对返回的 `rerun.ok`。事件写入成功也可能记录复跑失败并撤回相应依赖。
- 所有执行脚本的命令均须事先审计脚本，通过 `--approve-sha256` 显式授权对应摘要。不要从待验材料中自动提取并批准。

## 写作前后检查

先按[环境预检](agent-setup.md#环境预检)确认工具可用。`audit-structure` 读取 `--source`，`preflight-manuscript` 另需 `--pdf`、`--log` 和 `--mapping`。只读诊断不会登记预检。协调器提交 `preflight` 时附独立视觉报告（`contract=5` 下 `editor`/`edits` 可选，`outline` 的 `analysis` 亦可合并进大纲文件），面向外部投稿的稿件另附当日 `policy_check`。工具记录实际检查的输入和诊断。任何修订使用新文件路径，`manuscript` 必须匹配预检稿及其 `supplementary_evidence`；纯文字 `revise` 冻结新稿件时工具自动计算 `revision_diff`，仅当数学、公式、引文与 `claims-map` 零改动时自动写入 `carried_reviews` 继承前版已通过的 `correctness`/`novelty` 审稿。

## 终审导出与独立验包

1. 四份评审关闭重大问题后，独立终审核对[投稿要求](publication.md)。`finish` 先在临时目录构建、解压两包并复跑所需实验。全部通过才提交 `archive_check` 并进入 `ready`。最终审计报告单独登记，避免归档自引用。
2. 用 `package` 的 `--output` 指定新目录。工具重新核对材料、执行授权复跑并比较终审摘要。只有通过才生成可交付目录。独立保存 `state.final.archive_check.sha256` 的两项摘要。
3. 在没有原项目日志的环境中，`verify-bundle` 读取 `--folder` 下的两包。`--internal`、`--anonymous` 分别传入独立保存的摘要。三步中涉及实验的步骤均需显式授权。

## 文献与成本

公开元数据和版本定位用 `library`、`library-show`，保存全文须核对许可。详见[选题规范](topic-selection.md)。`library-impact` 可重复使用 `--also` 只读检查额外指定项目。`metrics` 分开报告质量记录和任务用量，未登记的值保持未知。
