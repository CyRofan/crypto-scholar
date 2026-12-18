# 状态与验证工具

两个 Skill 共用这套本地工具。日常使用可直接在[宿主 Agent](agent-setup.md)中下达任务。本文供协调器和维护者在仓库根目录操作，命令示例使用 POSIX shell。

**当前写入 contract 12，兼容历史 contract 1–11。** 直接跳到[证明图与成本](#contract-12-证明图与成本)、[任务恢复与预演](#contract-11-任务恢复与事件预演)、[补件与缓存](#contract-10-缓存与任务补件)、[研究质检](#contract-7-研究质检)、[投稿与表格](#contract-8-投稿与表格)、[视觉检查](#contract-9-篇章与视觉检查)或[主张映射与补读](#contract-6-审计与补读)。版本标题标注功能引入时间，后续规则叠加生效。

## 查看和恢复已有项目

在仓库根目录运行 `python3 -B tools/harness.py list` 查找项目名。列表为空时，确认当前仓库和项目父目录。下文用 `demo` 代表已有项目。使用自定义父目录时，将 `--root 父目录` 放在每条命令的子命令之前。

1. 按[检查步骤](#先检查再写入)核对记录、状态和下一步。中断后先查看 `plan.resume` 和[已有回执](#contract-11-任务恢复与事件预演)，只补派缺失任务。
2. 按 `plan.tasks` 和 `suggested_routes` 安排任务。`plan.shadow` 仅供[影子调度对照](research-rounds.md#影子调度)，不改变实际分派。协调器用 `pack` 隔离任务材料，并负责写入研究记录。
3. 用户选题后，主控在 `select` 中显式设置 `mode="autonomous"`。手动提交时省略该字段会使用分批模式。详见[轮次预算和停止条件](research-rounds.md)。

## Contract 12 证明图与成本

长会话可用 `plan demo --compact`。该视图省略 reported_usage 与 shadow.history，保留任务、预算、门禁、恢复和影子建议，并在生成的 pack_cmd 中加入 --compact。需要复盘时重新运行普通 plan。cost-report.by_role 给出各角色派发数、每次派发平均输入和总 Token、缓存量及用量覆盖率。每项均独立判断是否完整，未报告缓存不按零处理。总输入已包含其中的缓存部分。

先按[检查步骤](#先检查再写入)核对 `verify`、`status`、`plan`。下列只读示例使用默认的 `runs/demo/`，请换成实际项目名。查看整个证明图时省略 `--id`，追踪多个节点时可重复传入。

```sh
python3 -B tools/harness.py plan demo --compact
python3 -B tools/harness.py proof-graph demo --id G01
python3 -B tools/harness.py cost-report demo
```

proof-graph 的 edges 从结论指向前提，order 先列前提。affected 沿反向依赖追踪种子及下游。节点来自登记证据和显式子目标，每个需独立追踪的证明步骤各登记一个 G。用 depends_on 表达逻辑依赖，parent 仅表示层级。pending 是缺验证或缺定位的目标，blocked 还包括已撤回、缺失、成环及其下游。assumptions 单列契约、适用范围和版本变化。verified_goals 只表示登记状态和依赖结构有效，仍须核对独立复核、主张覆盖与 research_gate。

从 contract 12 开始，提交 verified 前须按依赖顺序完成上游验证，包括替代链。改变上游状态、证据、定位、验证类别、替代项或前提集合时，依赖它的已验证目标重开，记录 reopened_by。只改 note 不影响验证。历史事件不追溯重写。对旧记录先读图，发现遗漏时通过新事件重新核实。实际撤回仍用 withdraw，预估影响可用 proof-graph 或 repair-scope。

cost-report 与 metrics.efficiency 共用口径。仅计可识别为已派发的任务，重试和复核可能重叠。receipt_coverage 统计回执，token_coverage 统计有 tokens 或同时有 input_tokens、output_tokens 的任务。优先使用 tokens，缓存和推理用量不重复累加。reported_tokens 是已知小计，缺报时 total_tokens 和单位成本为 null。单位成本用项目累计用量除以当前有效目标数或当前课题未撤回登记主张数，跨选题时含旧成本。没有结果时不做除法。

duplicate_rate 按文件内容摘要计重复字节，expansion_rate 按领过补件的任务数计算。pack --compact 在校验后省去可由 inputs 键恢复的 allowed_files 和可由 ledger_cards 的 S/L/X 编号恢复的 available_nodes。白名单、摘要与补件权限不变，pack_bytes 仍计规范包。timing 从派发到返回或关闭计算已结束区间，busy_seconds 合并重叠，span_seconds 含空档，longest_task_seconds 表示最长单任务。时间来自事件登记，缺少依赖时间戳时不能推断真实执行关键路径。

## 先检查，再写入

已有项目先用前四条命令核对状态。后三条分别需要已提交的 A 路线草稿、已登记的稿件和实际存在的形式化文件，按阶段选用。把 `demo` 换成 `list` 返回的项目名。

```sh
python3 -B tools/harness.py list
python3 -B tools/harness.py verify demo
python3 -B tools/harness.py status demo
python3 -B tools/harness.py plan demo
python3 -B tools/harness.py pack demo --role proof --route A
python3 -B tools/harness.py audit-manuscript demo --id M01@1 --no-cache
python3 -B tools/harness.py formal --project demo --file proofs/thm.lean
```

新建时才运行 `python3 -B tools/harness.py init demo`。成功时 `phase` 为“发现”，`rev=0`。已有目录不会被覆盖。

- 以 `demo` 为例，项目目录默认为 `runs/demo/`。首字符用字母、数字或下划线，可含中文、点和连字符，最长 96 个字符，末尾不能是点。指定其他父目录时把 `--root 父目录` 放在子命令之前，每次保持一致。计划中的 `pack_cmd` 和审计命令按默认目录生成，使用自定义父目录时执行前也要补上 `--root`。旧的纯 Markdown 项目需先核对原始证据，不能直接当作已登记项目。
- 连续推进时给原 `apply` 命令追加 `--plan`，成功后仅返回同一写锁内的下一步计划与 `evidence` 数量，省去一次独立查询。旧查新记录缺项时返回含 `legacy_coverage` 的原回执，写入已完成，先核查再继续。保持恢复、结束及异常时的独立检查。
- `verify` 只读重放日志，检查事件、依赖、文件 SHA-256 与 STATE 视图。`ok=true` 表示记录一致。`status` 还返回完整状态。`plan` 返回机器可读的下一步确定性调度计划（含 `stage`、`autonomous_continue`、`human_input_required`、`parallelizable` 和具体 `pack` 命令），供全自动闭环连续推进。
- 状态输出可能含交接备注、评审、提议和材料路径。协调器留存完整输出，盲审只交付对应的 `pack` 包。用 `python3 -B tools/harness.py pack --help` 查询角色和参数。四个 `--referee-role` 取值为 `correctness`、`novelty`、`fit`、`writing`。隔离和任务重试见[轮次协议](research-rounds.md)。
- `apply demo --at N` 从标准输入或 `--file 路径`（同 `--input`）读取 UTF-8，可带 BOM。支持单个对象、非空对象数组或每行一个对象的 JSONL，忽略空行。N 为当前 `rev`，每个新增事件递增一次，重试以回执为准。先用 `--dry-run` 预演，检查 `complete` 和 `deferred`。禁止编造用户选择、补证或继续授权。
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

下面以新建的 demo 为例，展示从登记研究方向 `scope`、登记来源、候选表、用户选题、主控指定运行模式、拆解子目标、独立路线简报到审计的事件顺序。先创建实际证据文件，不能用示例占位内容充当审查或授权。每行一个事件，可按阶段整块提交。下列三个命令依次使用 `rev` 0、1、2，成功后为 5。等用户明确选择后再提交下一块。单独的故障、撤回和改投示例不属于这条顺序。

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
- `begin` 的 `routes` 须为剔除暂停路线后可用列表的非空前缀（受 `max_routes` 限制）。未暂停时可用 `{"A":...}`、`{"A":...,"B":...}`、`{"A":...,"B":...,"C":...}` 或 4 条并行路线。可选附带 `briefs` 冻结由独立历史摘要员生成的各路线简报（不同路线不能共用同一简报文件）。
- 草稿步骤可附 `deps`（非空有效 S/L/X 版本列表）与确定性复算摘要 `precheck`（含 `tool`、`ok` 及可选 `mode`/`vacuous`/`bottleneck_hop`/`issues`）。登记 C 时，主张的直接依赖与查新来源合起来须覆盖 `deps`。审核包的阅读顺序见[轮次协议](research-rounds.md)。
- 某条路线在 `draft` 阶段确认走不通时，可附 `"status":"dead_end"` 跳过该路线的验证；单稿验证 `*.proof` 发现不可修复致命漏洞时，可附 `"pass":false,"fatal":true` 短路跳过该路线的 `adversary`。若本轮所有路线均未通过 `proof`+`adversary`（零存活），状态机自动跳过 `cross` 直达结算。`cross` 支持按存活候选路线逐条给出 `"verdicts":{"A":true}`（或全部相同时简写 `"pass":true/false`）。

```jsonl
{"op":"step","step":"B.draft","file":"rounds/R001/B.md","context":"author-b"}
{"op":"step","step":"B.proof","file":"rounds/R001/B-proof.md","context":"proof-b","independent":true,"pass":true}
{"op":"step","step":"B.adversary","file":"rounds/R001/B-counter.md","context":"counter-b","independent":true,"pass":true}
{"op":"step","step":"cross","file":"rounds/R001/cross.md","context":"cross-1","independent":true,"verdicts":{"A":true,"B":false}}
{"op":"resolve","id":"Q01","file":"novelty/Q01-resolution.md","context":"novelty-q1","independent":true}
{"op":"close","file":"rounds/R001/record.md","progress":true,"failures":[{"category":"adaptive-query","routes":["B"],"evidence":"rounds/R001/record.md","reopen_condition":"有新的独立依据"}],"prover_directives":["所有归约草稿必须附游戏跳表与 λ=128 具体代入检验"],"verifier_directives":["使用 crypto game_hop 复算并核对具体界是否平凡化"]}
```

- `close` 按[重复失败与恢复](#重复失败与恢复)记录失败。可选附带 `prover_directives`、`verifier_directives` 和 `replace_directives`（每类指令默认收敛至最多 8 条）；也可随时在研究或暂停阶段用独立 `adapt` 事件增补或替换过程级指令：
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

下例假设贡献尚不足以匹配公开目标，故走内部报告流程。仅当届政策待核时应优先采用 [target_draft](publication.md#贡献定级和目标草稿)。分阶段提交，先到 `write` 为止，再准备真实稿件、[结构化映射](#contract-6-审计与补读)与[视觉报告](#contract-9-篇章与视觉检查)。本例映射中 C01@1 的直接依赖包括 L01@1 和查新来源 S01@1。未配置复跑入口的 X01@1 不参与这份稿件。冻结稿件后分别收齐独立审稿材料，再进行终审。

```jsonl
{"op":"significance","target":"C01@1","confidence":"medium","report":{"file":"claim-value.md","context":"claim-value","independent":true}}
{"op":"venue_lock","claims":["C01@1"],"version":"v1","policy":{"kind":"internal","identity":"Internal report","stage":"draft","track":"research","deadline":"rolling","rules":{"fallback":"贡献尚不足以匹配公开目标"},"pages":12,"class":"article","sections":[],"anonymous":true},"file":"venue/target-v1.md","template":"venue/template.md","candidates":"venue/options.md","author":"analyst","report":{"file":"venue/check.md","independent":true,"context":"policy"}}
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

冻结后用 `audit-manuscript` 配合 `--id`、`--claims-map` 和实际 `--log` 做专项扫描。默认读取冻结的主张表。未放行的 `review` 附 `issues`，逐项记录 `id`、`location`、`severity`（major 或 minor）和 `resolution`。正确性或创新性问题按研究缺口处理。

| 操作 | 事件示例与约束 |
|---|---|
| 交接 | `{"op":"note","text":"客户端、环境、已完成事项、缺失材料和下一步"}` |
| 过程适配 | `{"op":"adapt","prover":["..."],"verifier":["..."]}`，可选 `replace` 与 `file` |
| 子目标 | 开放项先登记编号、标题、状态。验证、替代和排除字段见[项目状态](project-state.md) |
| 暂停和恢复 | `{"op":"pause","reason":"待独立复核"}` 与 `{"op":"resume"}` |
| 纯文字返修 | `{"op":"revise","reason":"解释优势界"}`，上限为 `config.max_revisions`（全自动默认 5 次，分批默认 2 次） |
| 返回研究 | `{"op":"reopen","reason":"新增技术缺口"}`，失效节点先 `withdraw`。reopen 事件可设布尔 keep_plan，仅在核心主张、目标与大纲不变时保留批准计划，重新 write 仍检查研究门槛。 |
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

`X.experiment` 含 `script`、`input`、`output`、`environment`、字符串 `seed` 和 `tolerance`。脚本读标准输入，唯一参数是种子。整数 0 表示按字节一致，十进制字符串表示绝对容差。普通实验逐项比较，统计类按[性能实验](#性能实验)的聚合口径比较。

实验 experiment.mode 可设 kv_numeric，以空白分隔唯一的 key=十进制数，按键绝对容差比较。缺实验入口会返回 `missing_experiment`。

- `reproduce` 只读复查，不计入证据账本。macOS 上可选 `--restrict-project` 限制原项目读取、写入、联网和派生进程。默认 Python 隔离模式不能代替系统沙箱。
- 用作写作依据或补充材料时，协调器单独提交 `rerun` 事件，只填 `op` 和 `id`。核对返回的 `rerun.ok`。事件写入成功也可能记录复跑失败并撤回相应依赖。
- 所有执行脚本的命令均须事先审计脚本，通过 `--approve-sha256` 显式授权对应摘要。不要从待验材料中自动提取并批准。

## 写作前后检查

先按[环境预检](agent-setup.md#环境预检)确认工具可用。`audit-structure` 读取 `--source`，`preflight-manuscript` 另需 `--pdf`、`--log` 和 `--mapping`。只读诊断不会登记预检。协调器提交 `preflight` 时附独立视觉报告（自 contract 5 起 `editor`/`edits` 可选，`outline` 的 `analysis` 亦可合并进大纲文件），面向外部投稿的稿件另附当日 `policy_check`。工具记录实际检查的输入和诊断。任何修订使用新文件路径，`manuscript` 必须匹配预检稿及其 `supplementary_evidence`；纯文字 `revise` 冻结新稿件时工具自动计算 `revision_diff`，仅当差量为安全排版或白名单润色且证据一致时自动写入 `carried_reviews` 继承前版已通过的 `correctness`/`novelty` 审稿。

大纲 pages 须为正整数。预检 editor 与 edits 须成对提供或同时省略。Overfull hbox/vbox 不超过 2pt 告警，超过或无法解析则阻断。映射中的 X 自动纳入稿件依赖，须事先授权复跑。

pack --role referee --all-roles 一次返回尚未提交且未继承的各角色 packets。逐包隔离派发，禁止把整批转发给个人。修订时用 preflight.responses 冻结本版匿名 responses.md，禁止放入原始评语、身份、交接信息。技术差异和继承由工具计算。

预检页码列表交给 pack --role visual-reviewer --target <本版PDF> 的独立审查者。pack --role reproducer --target <X版本> 仅提供复跑入口和数据，脚本执行仍须独立授权。

## 终审导出与独立验包

1. 四份评审关闭重大问题后，独立终审核对[投稿要求](publication.md)。`finish` 先在临时目录构建、解压两包并复跑所需实验。全部通过才提交 `archive_check` 并进入 `ready`。最终审计报告单独登记，避免归档自引用。独立实验先逐项核对授权，再以至多四个线程隔离复跑。
2. 用 `package` 的 `--output` 指定新目录。工具重新核对材料、执行授权复跑并比较终审摘要。只有通过才生成可交付目录。独立保存 `state.final.archive_check.sha256` 的两项摘要。
3. 在没有原项目日志的环境中，`verify-bundle` 读取 `--folder` 下的两包。`--internal`、`--anonymous` 分别传入独立保存的摘要。三步中涉及实验的步骤均需显式授权。

## 文献与成本

公开元数据和版本定位用 `library`、`library-show`，保存全文须核对许可。详见[选题规范](topic-selection.md)。`library-impact` 可重复使用 `--also` 只读检查额外指定项目。`metrics` 分开报告质量记录和任务用量，未登记的值保持未知。

## Contract 6 审计与补读

旧记录按原版本回放，保留旧文件，修订用新目录。旧两字段主张表在新预检前须升版补齐。缺少明确返修基准时执行完整复审。

- 写作中运行 `python -B tools/harness.py --root <目录> audit-claims <项目> --source <源码> --mapping <映射>`。冻结后可只指定项目及可选 --id M01@1。预检、冻结、终审及新版稿件导出都会复查。
- 映射是非空数组。每条 C/L/X 记录含 node、label、唯一 statement_id、type、evidence、assumptions、locations。来源 S 可仅有节点及标签。C/L 的 evidence 列出节点全部直接依赖（含查新来源），assumptions 至少覆盖节点契约。locations 非空，每项使用含标签或引用的章节名、section-1 等序号或 abstract。主张类型包括 theorem、lemma、proposition、corollary、claim 和 construction。前五种需在对应环境内放置标签。
- X 的 type 为 experiment，evidence 只含该 X 版本，另填 metric、baseline、unit、source_field。每个直接依赖的实验及稿件补充实验均须映射和授权复跑。字段存在不能证明数值正确。独立审稿人逐项核对输出、比较对象、适用范围及摘要、引言、结论中的表述。缺映射表格和无明确引用的疑似贡献句需逐项处置告警。
- revision_diff 返回 category 和 review_reasons。只有明确 revise 后，格式变化 format_only、极窄的句首润色 prose_only 才可继承。technical_text、structural_change、evidence_change 和无法分类的文本变化均重新四审。不得手填差量或继承结论。
- verify.reading_queue 列出待处理来源及受影响主张。核心依赖未核实会暂停推进，背景来源只提示。全文挂载后由独立人员核对原文，在研究阶段通过 apply 提交 source_review，填写 previous、source、locator、impact、完整 affected_claims 与独立 report。不得复用作者或原查新上下文。no_change 后核对 verify.resolved_sources。uncertain 须换独立上下文复核。partial_overlap、requires_revision、covered 先处理受影响主张、撤回旧版本、检查子目标，以全文重新查新后再复核。核心贡献变更仍由用户重选。

## Contract 7 研究质检

### 适用范围

用 `python -B tools/harness.py --root <目录> audit-assumptions <项目>` 查看活跃 L/C 的依赖、复核状态、结构冲突、缺失项及与同编号低版本的变化。verify.assumption_audit 单列这些诊断，日志完整性与数学正确性分别判断。

register L/C 可在 crypto_contract 同级登记 applicability。下列五项需同时提供，无内容用空对象或空数组。parameters 为参数名到整数闭区间的映射，quantifiers 为变量名到 forall 或 exists 的映射，symbols 为符号名到定义的映射，exceptions 列例外，sources 列外部依据的 S 版本，须在依赖闭包中。复杂量词顺序、非整数区间和例外解除须另附证明并独立复核。

已有结构化依赖时不得省略相应契约或适用范围。检查参数包含关系、同名符号、量词、假设、例外和来源。不限范围的声明不能代替有限范围。缺失基础元数据返回告警。稿件映射中同步填写 model 和 applicability，逐句核对正文是否超出登记范围。

### 性能实验

用 `python -B tools/harness.py --root <目录> audit-experiments <项目>` 只读检查已冻结配置及输出，不执行脚本。新 performance=true 主张直接依赖的每个 X 必须有比较协议。普通实验沿用旧格式时报告缺失项。

1. 在 experiment 中添加 measurement、metric、unit、repetitions、warmup、aggregation、baseline_config。environment 为含 cpu、compiler、正整数 threads 的对象，可附 os、device。warmup 为非负预热次数，脚本完成预热后才输出样本。
2. baseline_config 指向项目内 JSON 文件。baseline 和 candidate 是两个配置对象，ablations 为有序的中间配置数组。每个配置含唯一 name、controls 和 parameters。controls 必须相同并与协议的 measurement、metric、unit、environment、repetitions、warmup 一致。参数键集一致，相邻配置恰好改变一项。检查代码与配置是否一致仍由独立人员完成。
3. 每行一个预热后样本，包含全部配置的 name=十进制值，以空白分隔。deterministic 和 simulation 用一行、identity 聚合、整数 0 字节比对或 kv_numeric 逐键容差。不能把计数或模拟输出标成实测时间。
4. statistical、wall_clock、hardware 使用 3–100000 行，mean 或 median，tolerance 用十进制字符串，按每个配置的聚合值比较绝对误差。墙钟单位限 ns、us、µs、μs、ms、s。脚本在一次授权执行中生成全部样本。样本数下限只用于防止单次输出，统计充分性、误差分布、硬件负载和环境真实性须另行判断。
5. X 的论文映射附 measurement，metric、unit 须匹配协议，baseline 取基线名，source_field 取已冻结输出中的配置名。比较协议和配置随内部包交付。

### 重复失败与恢复

close 的 failures 为数组，每项含稳定 category、非空 routes、独立可读的 evidence 路径、reopen_condition。无进展须说明失败，所有被否决路线须覆盖。旧 failure_modes 仍可用，按整轮路线归因，使用本轮总结作为证据。两种格式不能混用。不要在证据中放入交接备注或其他审稿报告。

同一课题同类原因按轮合并，按路线累计连续次数。第二次后，下一次 begin 用 differences 按失败编号说明实质变化，不能复用上次说明。连续第三次暂停对应路线。用 pack --role failure-reviewer --target F001 隔离复盘，按实际失败编号替换。不同原因可并行复盘，不能由涉事上下文自评。

独立复盘后提交 failure_review，填写 id、decision、rationale、report。hold 保留暂停，其他可用路线从剩余前缀开始。resume 另需 evidence 指向经复核的新依据，不能复制旧证据、复用复盘报告或修改冻结文件。复盘不重置研究额度。改变核心贡献须由用户重选。

## Contract 8 投稿与表格

以下操作使用同一项目父目录。查询命令只读。生成命令只在既有项目内新建缺失的 TeX 文件，遇到不同内容拒绝覆盖。

~~~sh
python -B tools/harness.py --root <目录> venue-list
python -B tools/harness.py --root <目录> venue-show --venue PKC --edition 2025
python -B tools/harness.py --root <目录> advise-venue --input <证据文件>
python -B tools/harness.py --root <目录> venue-check <项目>
python -B tools/harness.py --root <目录> template-check <项目> --source paper/v1/main.tex
python -B tools/harness.py --root <目录> generate-tables <项目> --mapping paper/v1/claims.json
python -B tools/harness.py --root <目录> generate-tables <项目> --mapping paper/v1/claims.json --check
~~~

- venue-show 不指定 --edition 时显示该目标已收录的全部历史记录。venue-check 检查锁定政策、日期约束及适用的外投档案，不联网。template-check 可省略 --source 使用当前稿件，检查类名、选项、常见版面覆盖、参考文献样式和本地模板 SHA-256。缺少起草模板时保留警告。正式外投仍核对完整模板清单、实际页数与匿名状态。
- 先授权复跑 X，再按 contract 7 完成实验映射。每个有比较协议的实验行须提供唯一的宏前缀 macro（可省略，按顺序生成 ResultA、ResultB 等，只能用英文字母）。precision 可省略，默认 2，支持 0–3 位。使用相同 label 将多行合成一张表。无比较协议的旧实验无法自动解析，须单独保留原表和人工核对记录。
- 生成文件默认放在映射同目录。映射另存时用 --source 指向既有主源码。导言区引入 \input{results-macros}，正文表格位置引入 \input{results-tables}，不要重复定义相同标签。使用 \ResultABaseline、\ResultAValue、\ResultAChange 引用基线、指定输出字段及变化率。变化率为 100 × (输出值 − 基线) / |基线|，带符号，基线为零显示 N/A。由未舍入聚合值计算，最终按最接近值舍入，正中间取偶数，消除负零。
- --check 核对文件内容。预检还检查是否引入源码、是否有重复定义。生成文件随稿件冻结，终审、导出与离线验包重新生成核对。修订时复制到新版本目录并重新生成需要变更的文件。旧日志无需改写，旧两字段映射须先迁移至结构化格式。

## Contract 9 篇章与视觉检查

- audit-manuscript 和 preflight-manuscript 的 warnings 含篇章提示，summary.discourse_warnings 为数量。位置指向源码文件及相关段落起始行。提示由写作审稿人逐项判断。
- 建议编译时启用 -synctex=1。先运行 preflight-manuscript，保留 pdf_sha256、visual_priority_pages、visual_reasons、coverage 和 unlocated。优先依据 .synctex.gz 定位物理页，缺失时参考 .aux 标签及 .log 溢出记录。无法可靠定位的风险项触发全检。--visual-limit 默认 6，只限制补充页，不能截断必检页。自定义时 preflight 事件填写同值 visual_limit。
- 将该版 PDF 及页码清单交给独立 visual-reviewer。报告起始两行分别写 PDF-SHA256: 后接实际 PDF 的 64 位小写摘要，以及 Pages: 后接逗号分隔的实查物理页码（从 1 开始）。随后逐页写结果与异常。页码须唯一、在范围内且覆盖清单，可多查邻页。每版独立保存，报告不得进入匿名包。
- 提交时工具重新计算摘要和必检页，冻结页码及报告。coverage 描述计划，visual_coverage 描述报告声明的覆盖。后续验包用冻结元数据，无需保存含本机路径的 SyncTeX。工具核查声明一致性，独立审查者仍须实际读图。

## Contract 10 缓存与任务补件

### 诊断缓存

audit-manuscript、preflight-manuscript、template-check 和 audit-experiments 复用部分确定性结果。传 --no-cache 强制重算。cache.hits、misses、bypasses 与 hit_rate 仅统计本次调用。项目下 .harness-cache/ 可含稿件片段和元数据，应与内部证据同等保护，不提交、不交给审稿人、不打包。缓存文件丢失或校验异常会重算。不使用缓存替代证据校验、独立审稿、当日政策核实、查新、写入门禁、正式预检或脚本复跑。 严格只读时在上述四个命令后加 `--no-cache`。

### 逐项补件

1. 协调器用 pack 生成任务。L0 为提示、约束和摘要，L1 为 inputs 及 allowed_files。L2 列在 available_on_request，只能按需申请。--output 创建隔离副本时只复制 L1。完整授权集合参与 input_digest。摘要员延迟领取账本原件，写作盲审延迟领取 BibTeX，终审先取得 PDF、主源码和映射。技术核验所需直接输入保留。
2. 按[轮次协议](research-rounds.md)登记 planned、dispatched。dispatched 或 running 时，协调器核对请求人与任务归属，在当前版本使用下列命令。task_id 取已登记任务编号，--input 必须逐字匹配该任务的补件路径。
~~~sh
python -B tools/harness.py --root <目录> pack-expand <项目> --task <任务编号> --input <相对路径> --reason <核对事项> --at <当前rev> --output <该任务隔离目录>
~~~
3. --output 指向项目外已有目录，不覆盖文件。省略时返回 content 和 encoding，二进制采用 base64。请勿将编码串用作模型上下文。每项只领取一次，成功后按返回的 rev 继续。过期任务失效后重派，禁止绕过白名单。旧任务没有冻结补件清单时须按原包执行或重新派发。
4. 任务回执可分别报告 input_tokens 与 output_tokens。metrics 的 reported_usage 记录活动分组，pack_bytes 为任务包 JSON 字节数，planned_input_bytes 统计初始文件，expanded_input_bytes 统计已领取文件。total_input_bytes 等于 unique_input_bytes 加 repeated_input_bytes，后两项按整个项目任务顺序以内容摘要去重。历史记录缺少逐路径计量时沿用原记录。counts 统计日志中的 reopen、单独 rerun 和终审复跑，独立外部验包不写日志。

## Contract 11 任务恢复与事件预演

~~~sh
python -B tools/harness.py --root <目录> tasks <项目>
python -B tools/harness.py --root <目录> recover <项目>
python -B tools/harness.py --root <目录> recover <项目> --at <当前rev>
python -B tools/harness.py --root <目录> retry-plan <项目>
python -B tools/harness.py --root <目录> apply <项目> --at <当前rev> --file <事件文件> --dry-run --plan
~~~

tasks 查看任务阶段、尝试号、租约和已有回执。recover 默认只读，先检查证据、视图、输入摘要和上下文。确认 close 列表后带 --at 才会追加 expired 或 invalid 事件。核对返回的 rev 后读取 retry-plan，使用新 task_id 和独立新上下文重新登记。命令不会启动代理，不会自动采纳回执或追加研究轮次。遇到冻结证据损坏先恢复原件，禁止更新摘要绕过校验。

planned 可填 lease_seconds，取 1–86400 的整数秒，默认 3600。每次进入 dispatched、running 重新起算。到期前可用 task_renew 携带 task_id、input_digest 和可选 lease_seconds 续租。截止时刻即过期。无常驻监控，查询及提交时检查。旧事件不补造过期时间。returned 和 validated 保留原回执，在 plan.resume 中继续核验或按原顺序批准。未返回的任务可用 task 状态 cancelled 或 superseded 及 reason 关闭，不纳入自动重试建议。业务阶段继续要求的工作在 plan 中仍可能出现，重新派发前核对取消原因。

apply --dry-run 在内存校验事件顺序、前置条件及证据。rev 保持原值，不写日志、视图、文献快照或冻结文件。预演可运行确定性工具如 pdfinfo。rerun、finish 的脚本和归档留给正式提交，在 deferred 中列明，complete=false 时不能声称已完成复跑或交付。即使预演成功，正式提交仍须检查当前 rev 和独立授权。

CLI 异常以退出码 2 向 stderr 输出 JSON。检查未放行以退出码 1 在 stdout 保留诊断。error 对象含 code、message、field、expected、received、recoverable。批次事件错误使用从 1 起算的 failed_event 和 op，JSONL 另标物理行号。版本冲突看 E_STATE_REVISION，租约超时看 E_STATE_LEASE_EXPIRED，冻结证据异常看 E_EVIDENCE_INTEGRITY，缺依赖看 E_EVIDENCE_DEPENDENCY，大纲页数看 E_OUTLINE_INVALID_PAGES。未细分的错误按模块返回 E_*_INVALID。
