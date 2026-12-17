# 章节设计

从[论文骨架](../templates/README.md#论文内容骨架)选择章节结构，按已核准的目标模板排版。默认首节为 Introduction，说明背景、最强基线、缺口、贡献、技术难点和适用边界。建议设置 Our Contributions 和 Technical Overview。仅在外投目标明确要求时用 `first_section` 指定其他首节。

## 大纲与正文

- 首节覆盖全部核心主张。外投大纲每节填写 `question`、`definitions`、`conclusion`、`references` 和 `evidence`。文献引用使用有效 S 编号，章节证据应在所选主张的依赖范围内，并包含本节贡献编号。
- 预检按批准的大纲核对必读章节及顺序。无法解析的章节命令须先展开。合并章节仍要保留核心证明，附录只放可跳读细节。独立审查者需复核论证与证据是否吻合。

## 篇幅与文件

- `page_scope` 默认 `all`，按整份 PDF 计页。`body` 适用于从第 1 页连续编号、文献或附录另起页的稿件。在正文末尾加入 `\typeout{CS-BODY-END=\thepage}`，紧接 `\clearpage` 或 `\newpage` 和文献或附录。核对日志中的分界页、PDF 总页数及视觉检查结果。
- `abstract_words` 按空白分词。`title_page` 要求独立标题页，仅进内部包。匿名稿中的公开代码仓库链接用 `public_links` 逐条说明归属依据。
- 启用 `source_bundle` 时，主 TeX 文件与 PDF 须在同一目录。已核准的依赖可位于该目录及其子目录，归档保留相对路径。逐一复核文件名与内容是否泄露身份，详见[投稿规范](publication.md#最终交付条件)。
