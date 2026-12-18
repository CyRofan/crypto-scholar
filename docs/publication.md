# 论文撰写与投稿规范

## 两次定位

选题时结合当前方向与[领域画像手册](domain-profiles.md)找暂定读者和相近论文。主贡献稳定后，在正式起草前锁定具体会议或期刊，已核实外投时细化到届次或栏目。候选池按方向涵盖综合与理论（CRYPTO、EUROCRYPT、ASIACRYPT、TCC、FOCS、STOC、ITCS、Journal of Cryptology、Designs, Codes and Cryptography）、公钥与后量子（PKC、PQCrypto、CT-RSA、SCN、ACNS、CANS、SAC、AFRICACRYPT、INDOCRYPT、LATINCRYPT、ProvSec）、对称密码（FSE/ToSC）、协议与应用安全（CCS、IEEE S&P、USENIX Security、NDSS、PoPETs）以及实现与形式化安全（CHES/TCHES、CSF、EuroS&P、HOST、COSADE）。依当期实际投稿机制判断，名单不表示当前开放或符合政策。

1. 从主办方、出版商、学会和实际投稿页核实身份、同行评审、主题和通道，排除无法核实的场所。看近期相近论文的贡献类型、验证强度及读者。不设硬性排名。
2. 用[投稿表](../templates/venue-report.md)按当届来源核对摘要注册和全文截止、时区与转换后的本地时间、模板、正文与附录页数、匿名、补充材料、预印本、双投、AI 使用与披露、费用。区分强制出版费、可选开放获取、注册与差旅。未知不能填零。
3. 在合规且能按期完成的目标中优先考虑主题和贡献匹配、学术质量，再比较时间余量和费用。列一个首选和最多两个有理由的备选。若 AI 参与程度与规则冲突则排除该目标。规则缺失或相互矛盾时记为待核，不能宣称合规。
4. 以官方投稿版本要求排版。目标变更时重新核对规则和稿件。所有目标均不合适时交内部研究报告及原因。定稿当天重新核对截稿状态与政策。

## 锁定与改投

- `rank-venues` 先检查硬条件，再按读者、证据、篇幅、时间、成本以 30/25/20/15/10 加权。费用未知时成本项不加分，有硬上限时排除。用 `only` 保留用户唯一指定目标。`ceiling` 与 `fee` 采用相同币种的最小单位整数。
- 外投 `venue_lock` 的 `comparison.candidates` 各含 `policy`、五项 `scores` 和 `reasons`。锁定的政策须与首选完全一致。事件另附比较文件 `candidates`、规则定位 `file`、模板清单 `template`、独立复核 `report` 和结构化 `profile`。按官方来源填写期次、截止时间、版式、声明、AI 使用与费用。完整字段见 [submission_profile](../tools/crypto_checks/novelty_venue.py)。
- 只有固定截止日期延后时，用 `deadline_update` 登记当日来源和独立复核。其他规则或目标变化用 `retarget` 记录原因与差异，重新锁定、审大纲、编译和审稿。若改变核心贡献，先让用户重选。
- 成果不足以匹配任何公开目标时，在内部报告的 `rules.fallback` 说明原因和重定位条件。保留相同的学术核查要求。

## 论文组织

按[学术写作](academic-writing.md)、[章节设计](paper-structure.md)和[数学表达](mathematical-writing.md)检查。目标锁定后才设计大纲。独立审查通过后提交 `write`，固定主张、目标和大纲版本。

建立主张表，再按目标模板组织英文 LaTeX。每条新主张关联命题版本、证据、前提、论文位置与审查结论。任何没有依据的新增结果退回研究。不得将失败结果、推测或启发式估计包装成定理。

- 摘要与引言说清问题、最强可比基线、改进和代价。除非检索足够支持，避免声称世界首次。
- 相关工作对照最接近的方案和通用转换，解释条件与未被覆盖的部分。核对每条 BibTeX 元数据及实际引用的版本。
- 预备知识、方案、定理及证明保持符号一致，写明安全定义、参数域与适用条件。关键内容按审稿人有义务阅读的范围安排。
- 对实证主张列出复现方法、原始数据、基线、波动和局限。记录模型在选题、推导、代码及写作中的实际作用，按政策生成披露草案，由人类确认。

## 视觉检查

独立 visual-reviewer 使用 fast 档，读取 preflight-manuscript.visual_priority_pages。只对清单页逐页用 pdftoppm -f N -l N 渲染并读图，检查标题、图表、公式、裁切、尾页与留白。异常扩展邻页，页码不可信或无法定位时全检。--visual-limit 默认 6，仅限制补充抽页，不截断必检页。记录实查页和问题，禁止将抽检报告为全检。

详见[视觉报告要求](state-tools.md#contract-9-篇章与视觉检查)。

## 独立评审和修订

冻结 M 版本，分别给四位独立审查者相同稿件和官方要求，按需附技术材料，不互发初评。

| 角色 | 主要证据 |
|---|---|
| 学术写作 | 动机、贡献归属、术语、证明可读性与章节衔接 |
| 正确性 | 最弱引理、游戏变换、反例、实验可重复性 |
| 创新性 | 已有覆盖链、最强基线、剩余贡献及重要性 |
| 目标匹配 | 读者价值、论证可读性、篇幅、匿名及政策 |

采用 Reject、Weak Reject、Borderline、Weak Accept、Accept 并说明置信度。每项问题有位置、严重性、修复证据和复验人。存在重大异议时不得靠多数票通过。技术问题回研究，覆盖问题回查新，文字问题回作者，政策问题重新选目标。采纳或驳回的依据另存为版本化回应文件。新稿件版本默认须分别登记四份新报告，不能复用旧报告路径；仅在纯文字返修（`revise`）经工具确定性 `manuscript_diff` 确认仅有白名单排版或润色变化且证据未变时，前版已通过的 `correctness`/`novelty` 独立审稿由 `carried_reviews` 自动继承，其余受影响角色仍须提交独立新报告。具体提交顺序见[工具手册](state-tools.md)。

## 最终交付条件

- 逐项对照编译后的 PDF、主张表、正式定理和实验，复核公式、表格、引用、页数、匿名元数据、补充文件名及可访问链接。未实际编译时报告缺口。
- 重新查新。主贡献无未决覆盖、证明或复现问题。核查官方规则，确保没有重大未决审稿意见。任何一项失败即列为研究中或待修订。
- 逐项核对目标允许的文件。匿名包默认含 `paper.pdf`，启用 `source_bundle` 时加入已核对的源码及依赖，保留子目录。独立标题页只进内部包。不能假定独立补充材料已自动打入匿名包。缺少必需文件时不得声称符合投稿要求。
- 外投 `finish` 当天重核政策，填写 `policy_date`。用 `ai_record` 绑定实际用途 `uses`、目标 `venue`、稿件 `manuscript` 和披露文件内可定位的 `locator`。跨日导出时，规则未变用 `policy_refresh` 关联新报告，规则有变则重新定位。
- 按[交付与验包](state-tools.md#终审导出与独立验包)导出。最终状态只表示待作者审核。模拟评审不代表录用，不代填作者声明、不发送、不提交。

## 贡献定级和目标草稿

advise-venue 从 stdin 或 --input 读取 claims 及五项证据。theory 取 incremental、tight、lower_bound、new_reduction 或 framework，pareto 为同口径改进百分数，empirical 取 math、dp、C、AVX2、hardware 或 system，formal 取 none、Lean、EasyCrypt 或 ProVerif，domain 取 public-key、foundations、symmetric、protocols 或 implementation。由分析员从锁定主张提取，定级仅供独立复核。目录为规划估值，非当届政策。

推荐 target_draft。policy.identity 从有效建议中选择，rules.evidence 保存上述输入并绑定 claims，rules.pending 列出 CFP、日期、AI 披露待核事项。stage 为 draft，deadline 为 next-cycle-tbd，按目录模板、匿名、页限及含 Introduction 的 sections 写作并独立盲审。finish 只交付目标草稿。交付首段写明目标、两备选、评级依据与差距、版式合规及人工清单。外投须重新锁定核实政策（external 或原 conference/journal），保留全部独立政策审查。internal 仅用于无匹配公开目标的结果。

## 七维目标评估

[版本化目录](../venues/catalog-v2.json) 给出 17 个起草画像。按领域、实证门槛及可选约束先筛选，随后计算匹配度。默认权重按 domain、innovation、theory、empirical、audience、length、policy 顺序为 25、25、15、15、10、5、5。weights 可按目标名称覆盖完整七项，均为非负整数且总和为 100。分数为内部启发式匹配度，未经录用数据校准。

在五项证据及 claims 之外，可传 pages、kind（conference、journal、any）、template、anonymous、audience（目录名称）、formal_checked，以及 policy_status（目标名到 confirmed、pending、blocked 的映射）。政策状态由分析员提交，仍须独立核实。形式化工具名称本身不计分。以实现或系统实测为依据锁定目标草稿时，主张依赖中须有已授权复跑的对应测量。系统无法仅凭测量记录断定使用的实现语言或系统覆盖程度。

roles 给出主投、冲刺和稳健备选。候选不足时允许空缺，同级备选须注明定位。ranked 给出分项、权重、缺口和待核事项，excluded 给出硬性排除原因。没有合格目标时返回空推荐，不放宽硬约束。锁定的具体选择可以是备选，交付须说明实际选择和推荐排序的区别。旧策略按 v1 回放，新锁定目标草稿使用 v2。已核实外投目标仍须通过既有 rank-venues、独立政策核验和当日复查。

具体模板来源见[模板与历史政策说明](../venues/README.md)，生成表格见[工具手册](state-tools.md)。
