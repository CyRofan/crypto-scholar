# 文献检索与新颖性审查

核心任务是给定已有结果集 K 和候选命题 C，尝试写出一条从 K 到 C 的推导。没搜到同名论文只说明该查询未命中。

## 检索范围

- **默认公开检索**。附件、`references/` 和其他指定目录只提供参考。以用户提出的问题和约束确定检索范围，独立查找目录以外的可比工作、不同技术路线和通用结果。即使用户要求改进某篇论文，也要核对后续工作。用公开术语检索，不外传未公开原文或私密细节。
- **明确限定材料**。用户要求“只根据所给材料分析”或盲审任务限制检索时，遵守允许范围。只报告材料内可推出的结果和未决问题，不把局部分析记为完整查新。
- **检索受阻**。记录未能访问的渠道、原文及其影响。关键覆盖疑点未排除时保留疑点，不能把访问失败当作未发现覆盖。

## 建立可以复核的文献集

- 先把命题拆成原语、构造接口、假设与分布、量词、安全游戏、敌手能力、模型、参数域、优势界、时间与查询资源、正确性和成本向量。每个可拆分的创新点单独编号。
- 至少走两条不同的检索路径。主题路径按当前研究方向（`scope.domain` / `scope.focus`）搜索原语、假设、攻击技术、性质和同义词。工具路径刻意去掉具体子方向标签（如不带“lattice”“isogeny”“SNARK”“AES”“MPC”等），搜索一般定理、compiler、transform、framework、generic attack、tightness、lower bound、impossibility、errata 等。用标题与作者查后续版本和引用它的工作。
- 按方向组合交叉关键词示例：
  - 公钥与后量子（如 KEM/签名/IBE/ABE）：`"implicit rejection" KEM reduction`、`"Fujisaki Okamoto" correctness failure tight QROM`、Fiat–Shamir 变体与提取/重编程条件、选择性与自适应安全通用转换。
  - 零知识与可验证计算：folding / accumulation compiler、IOP-to-SNARK transform、round-by-round soundness、Fiat–Shamir state restoration、polynomial commitment batching。
  - 对称密码设计与分析：indifferentiability / sponge capacity bound、impossible differential / integral / algebraic / Gröbner basis generic complexity、tweakable / beyond-birthday-bound mode。
  - 多方计算与协议：UC composition / round-compression compiler、malicious-to-semi-honest compiler、threshold / PAKE generic transformation 与并发下界。
- 从 [IACR ePrint](https://eprint.iacr.org/)、[DBLP](https://dblp.org/)、[arXiv](https://arxiv.org/)、正式出版物和作者主页核对出处。索引、摘要和搜索片段仅提供线索。对应同一工作合并版本，保留有实质差异的旧版和更正说明。
- 对最接近的工作及关键转换都检查前后向引用、勘误和附录。两轮扩展未新增实质候选时可记录暂时收敛。受限中止需列出未检索范围、缺失原文及具体影响。不可把查询失败记作零命中。

## 五层对照

| 层 | 要执行的检验 | 必须留下的证据 |
|---|---|---|
| 直接重复 | 统一符号、定义和安全游戏，逐条比较 | 版本、页码、定理、映射 |
| 隐含推论 | 特化参数、限制敌手、放松结论、整理不等式 | 代入和不等号方向、参数域 |
| 通用转换 | 对照每项输入保证和转换损失 | 前提来源、获得的性质、额外成本 |
| 多文组合 | 以前一输出接后一输入，检查所有中间接口 | 有向推导链、共享随机性、累计损失 |
| 实质贡献 | 将所有已覆盖部分扣除，与最强可比基线比较 | 剩余命题、影响和仍需的新论证 |

**覆盖方向。** 对候选声称的每个实例，候选前提必须足以满足已有定理所需前提，已有结论须能推出候选结论。已有工作若需要更强假设，须给出额外蕴含证明。某条转换不能使用，仅排除该条推导。若仅对部分参数成立，记录交集和剩余区域。

**定量推导。** 例如已有定理给出 $a \le q b + \epsilon$，另一结果给出 $b \le c+\delta$，且 $q\ge 0$。在同一资源映射下可得 $a\le q c+q\delta+\epsilon$。不能省掉 $q\delta$。同时重算归约运行时间、查询和成功概率。在相同安全目标下比较密钥、密文、签名长度和运算代价。

**证据表。** 每条边写成“来源版本及定理 → 参数与假设映射 → 中间输出 → 消耗的资源 → 未满足条件”。可疑接口包括单用户与多用户、经典与量子查询、独立与相关随机性、平均与最坏情况、完美正确性与非零失败、显式与隐式拒绝。不能仅靠原语名称相同连接。

## 判定与复查

先给每条路径标明使用了哪种方法，以及完整覆盖、只覆盖一部分、已证实断裂或仍待查证。关键结论须定位到实际读过的版本和定理或证明段。归约若依赖输入原语和通用转换两份结果，分别记录输入保证、接口桥接及转换后的输出。把推论中新增的数学步骤写出来，避免把不同约定下的数值当成直接复述。

判定某条路径已断裂前，检查其他给定条件能否补足同一前提。若有多个完全不同的证据指向同一结论，优先引用最直接的一条。不能将没有检查过的辅助文献当作证据。结构化路径、检索边界和总体结论必须互相一致。

| 判定 | 后续动作 |
|---|---|
| 已覆盖 | 存入排除记录，保留可引用的背景结果 |
| 部分覆盖 | 分拆剩余贡献，赋新版本并重做五层审查 |
| 尚未排除覆盖 | 登记具体疑点和一次探索额度，未消除则暂停该命题，不能投稿 |
| 在已完成审查范围内未发现覆盖 | 保留检索日期、范围、最接近结果及差异，允许推进 |

首次选题、主结果形成、定稿前均复查。修改关键假设、更新基线、发现勘误或出现新论文时立即重开受影响项。最终报告分别列明已证覆盖链、失效链和仍未知的链。

register S 的 access_level 默认为 full_pdf，受限时填 abstract_only。verify.reading_queue 与 finish.delivery.reading_queue 仅供作者，在 summary.md 列出，禁止进入正文。研究阶段运行 library-attach <proj> --source S07@1 --pdf references/2026-1708.pdf。挂载仅冻结新版本，旧摘要不自动升级为已读。按 affected_claims 独立补读、增量查新、升版引用并检查依赖后撤回失效版本。

补读按 [contract 6 工具手册](state-tools.md) 经 source_review 独立确认。abstract_only → fulltext_attached → fulltext_reviewed → impact_resolved。全文挂载、查新及影响判定分开记录。新增受影响主张或撤回全文会重新检查义务。
