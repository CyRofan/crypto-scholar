# 10　状态与验证工具

两个 Skill 共用这套本地工具。日常使用可直接在[宿主 Agent](agent-setup.md)中下达任务。本文供协调器和维护者在仓库根目录操作，命令示例使用 POSIX shell。

## 先检查，再写入

已有项目先执行以下只读命令。把 `demo` 换成 `list` 返回的项目名。

```sh
python3 -B tools/harness.py list
python3 -B tools/harness.py verify demo
python3 -B tools/harness.py status demo
python3 -B tools/harness.py pack demo --role proof --route A
python3 -B tools/harness.py audit-manuscript demo --id M01@1
```

新建时才运行 `python3 -B tools/harness.py init demo`。成功时 `phase` 为“发现”，`rev=0`，`remaining=3`。已有目录不会被覆盖。

- 项目名只传 `demo`，对应 `runs/demo/`。首字符用字母、数字或下划线，可含中文、点和连字符，最长 96 个字符，末尾不能是点。指定其他父目录时把 `--root 父目录` 放在子命令之前，每次保持一致。旧的纯 Markdown 项目需先核对原始证据，不能直接当作已登记项目。
- `verify` 只读重放日志，检查事件、依赖、文件 SHA-256 与 STATE 视图。`ok=true` 表示记录一致。阶段、研究方向 `scope`、疑点、实际报告内容和是否允许投稿必须另查。`status` 还返回完整状态。两者都含交接备注，盲审时仅由协调器检查，再通过只读命令 `pack demo --role <角色> [--round R001] [--route A] [--target 编号] [--referee-role correctness|novelty|fit]` 按角色白名单生成隔离任务包。`pack` 先验项目完整性，返回 `prompt`、`scope`、`domain_guides`、`recommended_tools`、`allowed_files`、`excluded_contexts` 与 `context`，自动隐藏 `note`、兄弟路线未验证草稿及其他审稿意见。可选角色：`scout`、`researcher`、`proof`、`adversary`、`cross`、`novelty`、`advisor`、`referee`、`auditor`、`lemma`。
- `apply demo --at N` 从标准输入或 `--input 路径` 读取单个 JSON 对象或非空数组。N 是刚读到的 rev。整批校验通过才写日志，每个事件使 rev 增加 1。成功后以返回的 rev 为准。不要编造用户选择、补证或继续授权。
- 日志与 `STATE.md` 分两次写入。命令被中断时，先复查 rev 和已完成步骤，避免重复提交。仅视图有误时用 `python3 -B tools/harness.py sync demo --at N` 重建，原有差异视图会另存备份。日志或证据异常按[恢复流程](project-state.md)处理。
- `file`、`pdf`、`manuscript.source` 和 `raw` 数组中的文件名均相对于**研究项目目录**。`paths[].source` 填来源编号（如 `S01@1`）。先保存证据再登记。文件须非空，路径不能含隐藏分量、上级跳转、符号链接，也不能指向根目录的 `STATE.md`。Markdown 不能残留模板占位符，JSON 须格式合法且无重复键。
- 发生冲突、检查失败或输出中断，先重新读取状态。退出码 0 表示命令执行成功（仍需看业务判定），1 表示检查发现不一致，2 表示输入、流程或 I/O 错误。不得通过直接改日志绕过。写入工具只由协调器使用。

## 选题、签发与结算

下面以新建的 demo 为例，展示从登记研究方向 `scope`、登记来源、候选表到审计的事件顺序。先创建实际证据文件，不能用示例占位内容充当审查或授权。每个 JSONL 代码块中，一行代表一个事件，逐条交给 `apply` 并使用最新 rev。`--input` 接受单个 JSON 对象或数组，不直接接受多行 JSONL。以下主线在空项目中依次提交共 25 个事件。

```sh
python3 -B tools/harness.py apply demo --at 0 <<'JSON'
{"op":"scope","domain":"后量子公钥密码","focus":"非零解密错误下的 KEM 紧致归约","profiles":["public-key","lattice"],"constraints":"聚焦理论归约与精确误差界，不做纯硬件实现","checklists":["核对拒绝语义与重加密条件","核对 ROM/QROM 查询计数"],"user":"研究后量子 KEM 在非零解密错误下的紧致归约"}
JSON
python3 -B tools/harness.py apply demo --at 1 <<'JSON'
{"op":"register","id":"S01@1","file":"sources/S01-v1.md","deps":[],"location":"原文 URL、修订日期、页码与定理号"}
JSON
python3 -B tools/harness.py apply demo --at 2 <<'JSON'
{"op":"offer","topics":[{"id":"T01@1","title":"同一安全游戏下改进损失","scores":[4,4,3,5,3,4],"novelty":"clear","risk":false,"test":"代入最强界","stop":"已被通用变换覆盖","file":"topics/T01-v1.md","audit":{"file":"novelty/T01-v1.md","context":"novelty-0","independent":true},"scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}]}
JSON
```

`scope` 事件用于锁定用户在提示词中指定的大方向（`domain`，必填）及可选的更细方向（`focus`）、适用的[领域画像](domain-profiles.md)数组（`profiles`，可多选，支持 `lattice`、`public-key`、`symmetric`、`zk`、`mpc-protocols`、`fhe-advanced`、`implementation`、`foundations`、`custom`）、边界约束（`constraints`）、细分方向专项必查项（`checklists`）与用户原话（`user`，必填）。`scope` 仅在发现与待选择阶段允许提交或调整；在待选择阶段调整 `scope` 会清空旧候选并返回发现阶段重新选题。研究开始后若要更换方向，须先 `reselect` 回到发现阶段。历史无 `scope` 事件的旧日志仍可按原语义完整重放。来源节点 `S` 可在发现和待选择阶段提前登记。新提交的 `offer` 会核对 `paths[].source` 均已登记有效；`clear` 课题除 `paths` 和 `scope` 外，还须附独立查新报告 `audit`（`file`、`context`、`independent=true`，且报告文件不能是课题档案本身）。`rank` 从标准输入或 `--input` 只读取上面的 topics 数组，不检查文件或已登记来源。可把返回的 topics 直接交给 offer，工具会重算 score 和 excluded，核对实际档案。课题内容、评分依据、查新报告或档案变更必须升版，禁止沿用旧 ID。六项评分顺序见[选题规范](topic-selection.md)。四种 novelty 值为 clear（已查范围未发现覆盖）、unknown（尚未排除）、partial（部分覆盖）、covered（已覆盖）。unknown 还要给 `doubt` 具体疑点。得分和查新标记须有证据。本例 `offer` 后应停在“待选择”，得分 77，剩余 3 轮。实际获得用户选择后才能提交 `select`；若所引来源在待选择期间被撤回，将拒绝选定该课题。下面假设进一步查证时出现了新疑点。

```jsonl
{"op":"select","topic":"T01@1","user":"用户实际选题原话","commitment":"固定游戏 G 和基线 B，改善查询损失","target":"暂定 PKC"}
{"op":"issue","id":"Q01","detail":"新发现的修订版是否已经处理非零错误"}
{"op":"begin","routes":{"A":"C01@1","B":"C02@1"}}
{"op":"step","step":"A.draft","file":"rounds/R001/A.md","context":"author-a"}
{"op":"step","step":"A.proof","file":"rounds/R001/A-proof.md","context":"proof-a","independent":true,"pass":true}
{"op":"step","step":"A.adversary","file":"rounds/R001/A-counter.md","context":"counter-a","independent":true,"pass":true}
```

- 选中 unknown 时在 select 中附 `"question":"Q01"` 自动登记，勿再 issue。其他新疑点按需 issue。每个项目保留疑点历史，禁止换编号重复探索。影响某个次要主张时先隔离该主张，issue 用于阻塞当前核心贡献的疑点。
- 单路线只填 A。同轮不同路线不能指向同一主张版本，历史轮次已尝试的主张版本重做时须升版。每次 begin 消耗一轮，创建对应的证据子目录可由协调器在写文件时完成。开始后补齐 A 及可能的 B 各自 draft、proof、adversary。若某条路线在 `draft` 阶段即确认走不通，可附 `"status":"dead_end"` 跳过该路线的 `proof` 与 `adversary` 而不中断兄弟路线；全部路线均为 `dead_end` 时无需 `cross`，可直接 `close`。每个 context 是实际独立会话标识，不能把同一会话改名。`pass=false` 表示该步骤已审但有问题。`cross` 支持按候选路线逐条给出 `"verdicts":{"A":true,"B":false}`（全部候选路线判定相同时也可简写 `"pass":true/false`），只有单稿复核与对应 `cross` 判定均通过的候选路线才可登记主张。
- 主张版本按实际命题填写。不同新命题用新编号或版本。每步保存并提交后才进入下一步。只恢复未完成步骤。每个步骤使用不同文件和独立上下文。

```jsonl
{"op":"step","step":"B.draft","file":"rounds/R001/B.md","context":"author-b"}
{"op":"step","step":"B.proof","file":"rounds/R001/B-proof.md","context":"proof-b","independent":true,"pass":true}
{"op":"step","step":"B.adversary","file":"rounds/R001/B-counter.md","context":"counter-b","independent":true,"pass":true}
{"op":"step","step":"cross","file":"rounds/R001/cross.md","context":"cross-1","independent":true,"verdicts":{"A":true,"B":true}}
{"op":"resolve","id":"Q01","file":"novelty/Q01-resolution.md","context":"novelty-q1","independent":true}
{"op":"close","file":"rounds/R001/record.md","progress":true,"failure_modes":["adaptive-query"]}
```

两路线共用一轮，`begin` 后余额为 2。`resolve` 须提供独立于本题草稿作者的 `context` 与 `independent=true`（不得复用草稿文件），并可按需附带 `sources`、`paths`、`scope` 做结构化核验。`close` 要求全部预期步骤都有结果，`pass=false` 或 `dead_end` 也算已完成，但不会放行对应主张；可选附带 `failure_modes` 标签数组记录本轮暴露的失败模式，供下轮 `pack` 注入研究员和顾问。`progress` 只记录有凭据的进展。不能完成的轮次可用 `{"op":"abort","file":"rounds/R001/failure.md","reason":"具体原因"}` 中止，不退款且该轮不能登记主贡献。未解核心疑点在结算时自动暂停，补证后 resolve 再 resume。连续两轮无进展时下一次 begin 须附 `diagnosis` 与 `test`，没有新检验就暂停。三轮后仅用户明确继续时发 `{"op":"new-batch","user":"实际原话"}`。材料齐备时可直接写作，无需新批次。

## 登记证据与撤回

以下为各类事件的字段示例，按需提交。L、X 的报告和 C 的查新记录均须实际独立复核。相同版本不能覆盖，依赖先登记。跨轮重复的基础结果可复用。每份独立报告提交前检查是否对应所列版本与结论。验证工具只能检查声明、完整性与依赖关系。

```jsonl
{"op":"register","id":"L01@1","file":"proofs/L01-v1.md","deps":["S01@1"],"author":"author-a","from_round":"R001","from_route":"A","verification":{"file":"reviews/L01-v1.md","context":"isolated-1","independent":true}}
{"op":"register","id":"D01@1","file":"dead-ends/D01-v1.md","deps":["S01@1"],"round":"R001","route":"B","category":"method_failed","summary":"直接混合在自适应查询下引入线性损失","reopen_if":"找到无需独立性假设的新混合论证","modes":["adaptive-query"]}
{"op":"register","id":"X01@1","file":"experiments/X01/report.md","raw":["experiments/X01/data.csv"],"deps":[],"author":"experimenter","reproduction":{"file":"experiments/X01/replay.md","context":"reproducer","independent":true}}
{"op":"register","id":"C01@1","file":"rounds/R001/A.md","deps":["L01@1"],"round":"R001","route":"A","performance":false,"novelty":{"claim":"C01@1","file":"novelty/C01-v1.md","context":"novelty-c1","independent":true,"decision":"clear","sources":["S01@1"],"layers":{"direct":"原文定位与差异","specialization":"参数代入","transform":"通用转换前提","composition":"组合链断点","residual":"剩余价值"},"scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}}
```

`novelty` 只读接收上述内层 novelty 对象，检查五层字段、来源编号与可选的独立审查标记。`eligible=true` 仅代表记录的判定允许继续。

- S、D 可在发现、待选择、研究或暂停时登记；L、X 可在研究或暂停时登记。L 可选附带 `from_round`（及 `from_route`）标记从失败或成功轮次提取的溯源。D 的 `category` 限 `falsified`（已证伪命题）、`method_failed`（方法行不通）、`insufficient_info`（资料不足）；登记 `falsified` 时须同时提供 `author` 与独立 `verification`。对 L 要核对独立复验，对 X 要核对重跑结果，`raw` 可列实验代码、输入、参数和原始数据。示例的 X、D 是独立材料，不是 C 的依赖。
- C 只能在研究阶段、无活动轮次且本题无未解疑点时登记。所指轮次须已正常结算并与当前课题匹配，对应路线不能为 `dead_end`。`id` 与 `file` 必须分别等于该路线签发的主张版本和草稿路径。该路线的 proof、adversary 与对应 `cross` 判定均须通过；`novelty` 须附独立于草稿作者的 `context` 与 `independent=true`，且查新报告不得复用草稿或轮次步骤文件。`performance=true` 时直接依赖须含有效 X。

发现来源勘误时提交 `{"op":"withdraw","id":"S01@1","reason":"勘误新增前提 P，旧证明未满足"}`。下游 L、C、X、M 会暂停引用。若影响当前写作或已审稿件，回到研究。旧版永久留存，新版逐个重新登记。专项只读检查仅报告应撤回的节点。

## 查新证据字段

单独 `rank` 可作预评分。正式 `offer` 的 clear 题和新登记的 C 主张都需要 `scope` 和非空 `paths`。第二阶段的旧日志可按原规则重放。`verify` 对缺少这些证据的旧记录返回 `legacy_coverage`，即使文件一致也需补查。重新选题或写作前提交新版本。命令 `novelty` 收到旧格式时显示缺项并返回 eligible=false。

- scope 写明实际检索边界、其他可能路径和剩余贡献。不要把一条转换失败当成全球新颖。
- paths 每条给出 kind（direct、specialization、transform、composition）、source（S 编号）、locator（原文版本与位置）、mapping（参数、假设、接口及损失）和 result。组合时为每个关键来源分别标明其在整条路径中的作用，result 描述整条路径对目标的覆盖程度。登记 C 时所引 S 都要出现在 sources，并在项目里有效。
- 判定优先级与 `check_paths` 一致。任一路径为 `full`，总体必须是 `covered`。没有完整覆盖时，`part` 要求 `partial`，若兼有 `open` 也可记 `unknown`。只有 `open` 和可能的 `blocked` 时只能记 `unknown`。`blocked` 表示已有证据说明该推导断裂。只有所有已列路径都 blocked，且给出独立检索及剩余价值的 scope 后，clear 才可能被放行。除 full 外都须写 gap，full 不得有 gap。
- 路径中可选填文末的 `bound` 对象。若系数检查显示缺项，不允许把这条链记作 full。使用另一条证明时单列路径，不能把遗漏项涂掉。当前工具核对结构化声明之间的一致性，无法验证任意自然语言是否忠实转录了定理。

## 从主张到待作者审核

```jsonl
{"op":"write","claims":["C01@1"],"target":"具体届次或期刊栏目","file":"venue/target-v1.md"}
{"op":"manuscript","id":"M01@1","author":"writer","pdf":"paper/v1/main.pdf","source":"paper/v1/main.tex"}
{"op":"review","id":"M01@1","role":"correctness","cleared":true,"report":{"file":"reviews/v1/correctness.md","context":"referee-1","independent":true}}
{"op":"review","id":"M01@1","role":"novelty","cleared":true,"report":{"file":"reviews/v1/novelty.md","context":"referee-2","independent":true}}
{"op":"review","id":"M01@1","role":"fit","cleared":true,"report":{"file":"reviews/v1/fit.md","context":"referee-3","independent":true}}
{"op":"finish","id":"M01@1","checks":{"novelty":true,"policy":true,"disclosure":true,"anonymous":true,"compiled":true,"citations":true,"reproduction":true,"responses":true,"packages":true},"report":{"file":"reviews/v1/final.md","context":"auditor","independent":true}}
```

`write` 前按[投稿规范](publication.md)核实正式目标。当前稿每个角色只能登记一次。`cleared` 表示没有未关闭的重大问题。三位审稿者及定稿审计者均须与论文作者、所涉主张和引理/实验作者上下文分离，且不得复用任意已有审稿或审计报告文件。通过 `finish` 后阶段为“待作者审核”。每个检查项都需在审计报告中提供对应依据，不适用须解释。定稿审计前可先运行只读命令 `python3 -B tools/harness.py audit-manuscript demo [--id M01@1] [--bib ...] [--log ...] [--claims-map ...] [--forbidden-term ...]` 静态扫描 LaTeX 交叉引用、BibTeX 键、模板占位符、`TODO`/`FIXME`、非匿名 `\author`/`\thanks`/本机路径/明文 PDF `/Author` 元数据、编译日志错误以及主张映射表与已登记非撤回节点的一致性；静态扫描仍不替代人工读成稿和版面核查。审计通过也不自动投稿。

| 操作 | 事件示例与约束 |
|---|---|
| 交接 | `{"op":"note","text":"客户端、环境、已完成事项、缺失材料和下一步"}` |
| 暂停和恢复 | `{"op":"pause","reason":"待独立复核"}` 与 `{"op":"resume"}`，中断未进入暂停时直接补未完步骤 |
| 纯文字返修 | `{"op":"revise","reason":"解释优势界"}`，每次重新提交新 M 版本及评审，修订计数按本次选题累计，`reopen` 和 `resume` 不会清零 |
| 返回研究 | `{"op":"reopen","reason":"新增技术缺口"}`，失效的节点还须 withdraw |
| 重新选题 | `{"op":"reselect","reason":"核心已被覆盖"}`，先结算或中止活跃轮次，可按需用 `scope` 调整方向，再提交新题并等用户选择 |
| 终止 | `{"op":"end","reason":"实际原因"}`，保留记录。终止后只允许撤回旧节点，无法用 `resume` 复活 |

## 只读数值检查

```sh
python3 -B tools/harness.py bound <<'JSON'
{"chain":[{"from":"a(t)","to":"b(t+2)","scale":3,"terms":{"epsilon":1}},{"from":"b(t+2)","to":"c(2t+4)","scale":1,"terms":{"delta":1}}],"goal":{"c(2t+4)":3,"epsilon":1}}
JSON
```

支持两种归约输入：线性链（`chain` 每行表示 `from ≤ scale × to + terms`）与分支 DAG 归约（`root` + `steps`，每行表示 `from ≤ Σ coeff × term`）。系数支持非负整数、分数字符串（如 `"1/3"`）以及非负符号多项式（如 `"2*q_H + 1"`、`"(q_H + 1)*q_D^2"`）。每步还可附带可选 `cost`，配合顶层 `resources`（`initial` 与 `budget`）同时核算时间与查询开销。所有符号按相互独立的非负量处理。上例得到 `deficit={"delta":"3"}`，说明直接组合比目标多出 3δ。下面示例展示带符号系数、分支归约与资源预算的核验：

```sh
python3 -B tools/harness.py bound <<'JSON'
{"root":"Adv_CCA","steps":[{"from":"Adv_CCA","terms":{"Adv_OW":"2*q_H","Adv_MAC":1,"delta":"q_H + 1"},"cost":{"t":"q_H","q_H":1}},{"from":"Adv_OW","terms":{"Adv_LWE":1,"eps":1},"cost":{"t":"q_D"}}],"goal":{"Adv_LWE":"2*q_H","Adv_MAC":1,"delta":"q_H + 1","eps":"2*q_H"},"resources":{"initial":{"t":"t_A","q_H":"q_A"},"budget":{"t":"t_A + q_H + q_D","q_H":"q_A + 1"}}}
JSON
```

输出 `implied_by_coefficients=false` 不证明目标为假，`true` 也不证明定理本身可用。

跨方向密码学参数的只读确定性核验使用 `crypto` 子命令，支持三种模式：`field_group`（素域/群阶素性、余因子整除、FFT/FRI 所需 2-adic 阶与通用群平方根安全比特）、`birthday`（生日碰撞界与海绵结构容量 $c/2$ 核验）与 `soundness`（Schwartz-Zippel、并行重复与单轮 Fiat-Shamir 可靠性误差精确有理数合成）：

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
```

格密码参数与有限分布的只读确定性核验使用 `lattice` 子命令，支持三种模式：`ring_ntt`（环次数、模数素性、完全/不完全 NTT 同余条件及字节大小）、`gaussian`（$\sigma$ 与 $s = \sqrt{2\pi}\sigma$ 口径换算、对照误差诊断及 Banaszczyk 尾界）与 `convolution`（$\mathrm{CBD}_\eta$、有界均匀及自定义有限 PMF 的精确卷积、并集界与独立同分布假设对照）：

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
```
