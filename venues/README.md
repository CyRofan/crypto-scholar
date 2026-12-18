# 投稿画像与历史政策

catalog-v2.json 是起草规划数据。分值、领域顺序、建议页数和匿名要求不代表当前征稿政策。已用于日志的目录版本保留不变，调整画像时新建版本并保留旧评分逻辑。

| 已核实的历史投稿说明 | 初投稿正文口径 |
| --- | --- |
| [PKC 2025](https://pkc.iacr.org/2025/papersubmission.php) | 匿名 LNCS，正文至多 30 页，不含参考文献和辅助材料 |
| [USENIX Security 2025](https://www.usenix.org/conference/usenixsecurity25/submission-policies-and-instructions) | 匿名，正文至多 13 页，伦理与开放科学可另用一页 |

[模板摘要清单](templates/2026-12-18.json) 独立于征稿年份。2026-12-18 从 [Springer LNCS 作者指南](https://link.springer.com/series/558/information-for-authors-and-editors) 所链接 ZIP 读取 llncs.cls 2.25 和 splncs04.bst，从 [USENIX 官方模板页](https://www.usenix.org/conferences/author-resources/paper-templates) 核对 article 类、选项和 usenix2019_v3.sty。按原始字节计算 SHA-256，换行转换也会改变摘要。仓库仅保存来源、版本与摘要，不重新分发模板文件。

新增政策时按目录中的 slug 建立 policies/<年份>.json，依据该届官方原文记录链接、核验日期、版式与页数口径。新模板清单另存日期版本，不据此推断旧征稿期所用文件版本。未收录的年份不能从规划值推断。
