# 10　状态与验证工具

这是两个项目级 Skill 共用的操作说明。用户直接在桌面聊天下达任务即可。以下命令供桌面模型在项目根目录执行。工具仅使用 Python 3.9+ 标准库，不接网络、模型或其他桌面端。

## 启动与读写

```sh
python3 -B tools/harness.py list
python3 -B tools/harness.py init demo
python3 -B tools/harness.py verify demo
python3 -B tools/harness.py status demo
```

- 项目名只传 `demo`，对应 `runs/demo/`。由协调器选用日期加简短主题，冲突时递增编号。离线演练只读。用户明确要求隔离测试时，可在子命令之前传 `--root 临时父目录`，每次都指定同一路径。已有目录不会被覆盖。旧的纯 Markdown 目录可按原协议只读查看，新建独立项目后按证据人工重建事件，不能假装已验证。
- `verify` 只读重放日志，检查事件、依赖、文件 SHA-256 与 STATE 视图。`ok=true` 表示记录一致。阶段、疑点、实际报告内容和是否允许投稿必须另查。`status` 返回完整状态，可能包含其他审查意见，不交给盲审者。
- `apply demo --at N` 从标准输入或 `--input 路径` 读取单个 JSON 对象或非空数组。N 是刚读到的 rev。一次提交全部通过才写入，每个事件增加 1。成功后用返回的 rev，不能猜测。未授权时不能伪造用户选择、补证或新批次。
- 目录中的 `.harness.json` 是可重放的本地事件日志，`.lock` 用于协调进程。`STATE.md` 是生成的中文摘要。只在最后一次提交中断或手动改动视图时，先核对日志，再用 `sync demo --at N` 重建视图，存在的差异视图会另存备份。日志受损时从可信备份恢复。哈希链用于发现意外损坏，不能抵抗具有本机写权限的蓄意篡改。
- 所有 file、pdf、source、raw 都是**项目目录内相对路径**。先实际保存材料，再提交事件。使用带版本的独立文件，不得用持续追加的总表代替快照。不得用未填模板、空文件、目录或符号链接。冻结后不要原地修改。若意外改动，先将改动另存新版本，再从可信备份恢复原件。无法恢复则停止放行。勘误另存并按下文撤回旧节点。
- 发生冲突、检查失败或输出中断，先重新读取状态。退出码 0 表示命令执行成功（仍需看业务判定），1 表示检查发现不一致，2 表示输入、流程或 I/O 错误。不得通过直接改日志绕过。写入工具只由协调器使用。

## 选题、签发与结算

以下 JSON 示例约定所列证据已实际存在。示例文字和上下文编号不得当作真实报告或授权。

```sh
python3 -B tools/harness.py apply demo --at 0 <<'JSON'
{"op":"offer","topics":[{"id":"T01@1","title":"同一安全游戏下改进损失","scores":[4,4,3,5,3,4],"novelty":"clear","risk":false,"test":"代入最强界","stop":"已被通用变换覆盖","file":"topics/T01-v1.md","scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}]}
JSON
```

`rank` 单独读取上面 topics 数组，不要求文件存在。可把返回的 topics 直接交给 offer，工具会重算 score 和 excluded，核对实际档案。课题内容、评分依据或档案变更必须升版，禁止沿用旧 ID。六项评分顺序见[选题规范](topic-selection.md)。四种 novelty 值为 clear（已查范围未发现覆盖）、unknown（尚未排除）、partial（部分覆盖）、covered（已覆盖）。unknown 还要给 `doubt` 具体疑点。得分和查新标记须有证据。等待用户选择后，分别提交下列事件，每行是一次独立操作。

```jsonl
{"op":"select","topic":"T01@1","user":"用户实际选题原话","commitment":"固定游戏 G 和基线 B，改善查询损失","target":"暂定 PKC"}
{"op":"issue","id":"Q01","detail":"定理 3 适用性尚未确认"}
{"op":"begin","routes":{"A":"C01@1","B":"C02@1"}}
{"op":"step","step":"A.draft","file":"rounds/R001/A.md","context":"author-a"}
{"op":"step","step":"A.proof","file":"rounds/R001/A-proof.md","context":"proof-a","independent":true,"pass":true}
{"op":"step","step":"A.adversary","file":"rounds/R001/A-counter.md","context":"counter-a","independent":true,"pass":true}
```

- 选中 unknown 时在 select 中附 `"question":"Q01"` 自动登记，勿再 issue。其他新疑点按需 issue。每个项目保留疑点历史，禁止换编号重复探索。影响某个次要主张时先隔离该主张，issue 用于阻塞当前核心贡献的疑点。
- 单路线只填 A。每次 begin 消耗一轮，创建对应的证据子目录可由协调器在写文件时完成。开始后补齐 A 及可能的 B 各自 draft、proof、adversary。每个 context 是实际独立会话标识，不能把同一会话改名。`pass=false` 表示该步骤已审但有问题。cross 针对整轮，只有通过的路线才可登记，整轮横审未过需先修复。
- 主张版本按实际命题填写。不同新命题用新编号或版本。每步保存并提交后才进入下一步。只恢复未完成步骤。每个步骤使用不同文件和独立上下文。

```jsonl
{"op":"step","step":"cross","file":"rounds/R001/cross.md","context":"cross-1","independent":true,"pass":true}
{"op":"resolve","id":"Q01","file":"novelty/Q01-resolution.md"}
{"op":"close","file":"rounds/R001/record.md","progress":true}
```

progress 只记录有凭据的进展。不能完成的轮次可用 `{"op":"abort","file":"rounds/R001/failure.md","reason":"具体原因"}` 中止，不退款且该轮不能登记主贡献。未解核心疑点在结算时自动暂停，补证后 resolve 再 resume。连续两轮无进展时下一次 begin 须附 `diagnosis` 与 `test`，没有新检验就暂停。三轮后仅用户明确继续时发 `{"op":"new-batch","user":"实际原话"}`。材料齐备时可直接写作，无需新批次。

## 登记证据与撤回

以下为各类事件的字段示例，按需提交。L、X 的报告和 C 的查新记录均须实际独立复核。相同版本不能覆盖，依赖先登记。跨轮重复的基础结果可复用。每份独立报告提交前检查是否对应所列版本与结论。验证工具只能检查声明、完整性与依赖关系。

```jsonl
{"op":"register","id":"S01@1","file":"sources/S01-v1.md","deps":[],"location":"原文 URL、修订日期、页码与定理号"}
{"op":"register","id":"L01@1","file":"proofs/L01-v1.md","deps":["S01@1"],"author":"author-a","verification":{"file":"reviews/L01-v1.md","context":"isolated-1","independent":true}}
{"op":"register","id":"X01@1","file":"experiments/X01/report.md","raw":["experiments/X01/data.csv"],"deps":[],"author":"experimenter","reproduction":{"file":"experiments/X01/replay.md","context":"reproducer","independent":true}}
{"op":"register","id":"C01@1","file":"rounds/R001/A.md","deps":["L01@1"],"round":"R001","route":"A","performance":false,"novelty":{"claim":"C01@1","file":"novelty/C01-v1.md","decision":"clear","sources":["S01@1"],"layers":{"direct":"原文定位与差异","specialization":"参数代入","transform":"通用转换前提","composition":"组合链断点","residual":"剩余价值"},"scope":"已核对同类方案、一般转换和后续版本，剩余贡献是允许非零错误","paths":[{"kind":"transform","source":"S01@1","locator":"修订本定理 3","mapping":"转换要求完美正确，候选允许小概率错误","result":"blocked","gap":"无法从非零错误推出完美正确性"}]}}
```

`novelty` 命令只读接收上述内层 novelty 对象，检查五层字段和来源编号，输出 eligible 仅代表记录的判定允许继续。实际登记时另查来源节点、审查通过情况与草稿版本。performance 为 true 时，deps 必须包含已复现 X。登记时将实验代码、版本、必要的参数文件和原始数据一同列入 raw。

发现来源勘误时提交 `{"op":"withdraw","id":"S01@1","reason":"勘误新增前提 P，旧证明未满足"}`。下游 L、C、X、M 会暂停引用。若影响当前写作或已审稿件，回到研究。旧版永久留存，新版逐个重新登记。专项只读检查仅报告应撤回的节点。

## 查新证据字段

单独 `rank` 可作预评分。正式 `offer` 的 clear 题和新登记的 C 主张都需要 `scope` 和非空 `paths`。第二阶段的旧日志可按原规则重放。`verify` 对缺少这些证据的旧记录返回 `legacy_coverage`，即使文件一致也需补查。重新选题或写作前提交新版本。命令 `novelty` 收到旧格式时显示缺项并返回 eligible=false。

- scope 写明实际检索边界、其他可能路径和剩余贡献。不要把一条转换失败当成全球新颖。
- paths 每条给出 kind（direct、specialization、transform、composition）、source（S 编号）、locator（原文版本与位置）、mapping（参数、假设、接口及损失）和 result。组合时为每个关键来源分别标明其在整条路径中的作用，result 描述整条路径对目标的覆盖程度。登记 C 时所引 S 都要出现在 sources，并在项目里有效。
- full 表示整个目标被推出，decision 必须 covered。part 表示只推出一部分，判 partial 并拆分。open 表示未决，只能 unknown。part 与 open 并存时可记 partial 或 unknown。blocked 表示已有证据说明推导断裂。只有所有已列路径都 blocked，且给出独立检索及剩余价值的 scope 后，clear 才可能被放行。除 full 外都须写 gap，full 不得有 gap。
- 路径中可选填下节 bound 对象。若系数检查显示缺项，不允许把这条链记作 full。使用另一条证明时单列路径，不能把遗漏项涂掉。当前工具核对结构化声明之间的一致性，无法验证任意自然语言是否忠实转录了定理。

## 从主张到待作者审核

```jsonl
{"op":"write","claims":["C01@1"],"target":"具体届次或期刊栏目","file":"venue/target-v1.md"}
{"op":"manuscript","id":"M01@1","author":"writer","pdf":"paper/v1/main.pdf","source":"paper/v1/main.tex"}
{"op":"review","id":"M01@1","role":"correctness","cleared":true,"report":{"file":"reviews/v1/correctness.md","context":"referee-1","independent":true}}
{"op":"finish","id":"M01@1","checks":{"novelty":true,"policy":true,"disclosure":true,"anonymous":true,"compiled":true,"citations":true,"reproduction":true,"responses":true,"packages":true},"report":{"file":"reviews/v1/final.md","context":"auditor","independent":true}}
```

write 前按[投稿规范](publication.md)核实正式目标。finish 前对 correctness、novelty、fit 分别提交独立 review。cleared 代表没有未关闭重大问题。每个检查项都需在审计报告中提供对应依据，不适用须解释。程序只查 PDF 文件头，编译、排版与匿名仍须读成稿。审计通过也不自动投稿。

| 操作 | 事件示例与约束 |
|---|---|
| 交接 | `{"op":"note","text":"客户端、环境、已完成事项、缺失材料和下一步"}` |
| 暂停和恢复 | `{"op":"pause","reason":"待独立复核"}` 与 `{"op":"resume"}`，中断未进入暂停时直接补未完步骤 |
| 纯文字返修 | `{"op":"revise","reason":"解释优势界"}`，最多两次，重新提交新 M 版本及评审 |
| 返回研究 | `{"op":"reopen","reason":"新增技术缺口"}`，失效的节点还须 withdraw |
| 重新选题 | `{"op":"reselect","reason":"核心已被覆盖"}`，先结算或中止活跃轮次，再提交新题并等用户选择 |
| 终止 | `{"op":"end","reason":"实际原因"}`，保留记录 |

## 只读数值检查

```sh
python3 -B tools/harness.py bound <<'JSON'
{"chain":[{"from":"a(t)","to":"b(t+2)","scale":3,"terms":{"epsilon":1}},{"from":"b(t+2)","to":"c(2t+4)","scale":1,"terms":{"delta":1}}],"goal":{"c(2t+4)":3,"epsilon":1}}
JSON
```

每行表示 from ≤ scale × to + terms 的线性组合。系数为非负整数或分数字符串，例如 `"1/3"`。所有符号按相互独立的非负量处理，资源代入必须预先完成。该例得到 `deficit={"delta":"3"}`，说明直接组合比目标多出 3δ。输出 false 不证明目标为假，true 也不证明定理本身可用。
