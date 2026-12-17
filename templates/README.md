# 研究记录模板

将空白模板复制到实际项目后填写。所有方括号占位项都要替换。可继续编辑的索引与已登记的证据文件分开保存。每份记录保留编号、版本、日期和来源。复制模板后，按新文件位置调整其中指向仓库手册的链接。每条证据给出可打开的相对路径或原文链接及精确位置。未知写明影响与补齐方式，不适用写原因。

| 模板 | 项目内建议位置 | 谁返回材料 |
|---|---|---|
| [研究状态](research-state.md) | 工具不可用时的手工交接包，勿覆盖自动生成的 STATE.md | 协调器 |
| [课题](topic-proposal.md) | topics/T01-v1.md | 选题员 |
| [来源与检索](literature.md) | literature.md 汇总，sources/S01-v1.md 存单条来源 | 检索及查新人员 |
| [覆盖矩阵](novelty-matrix.md) | novelty/C01-v1.md | 查新审查者 |
| [路线简报](route-brief.md) | rounds/R001/brief-A.md 等（随 `begin.briefs` 冻结） | 路线历史摘要员 |
| [轮次记录](research-record.md) | rounds/R001/record.md | 协调器汇总 |
| [失败记录](dead-ends.md) | dead-ends.md 汇总，dead-ends/D01-v1.md 存单条失败记录 | 顾问 |
| [验证账本](verified-ledger.md) | ledger.md 汇总，proofs/L01-v1.md 存独立引理 | 账本审计员 |
| [实验报告](experiment-report.md) | experiments/X01/report.md | 实验员与复现者 |
| [投稿定位](venue-report.md) | venue/target-v1.md | 投稿分析员 |
| [主张与交付核对](manuscript-audit.md) | paper/audit.md | 作者与成稿审计员 |
| [审稿意见](referee-report.md) | reviews/v1/correctness.md 等，回应另存 | 独立审稿者 |

同一项目的公共文件由协调器统一合并。目录约定和版本规则见[知识管理](../docs/project-state.md)。

## 论文内容骨架

按[章节设计](../docs/paper-structure.md)选择[构造](papers/construction.tex)、[安全证明](papers/security-proof.tex)、[密码分析](papers/cryptanalysis.tex)、[理论结果](papers/theoretical-result.tex)、[实现](papers/implementation.tex)或[综述](papers/survey.tex)。只取章节结构，文档类、版式和必需声明以已核目标为准。
