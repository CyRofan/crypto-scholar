# 章节设计
从 templates/papers 选内容骨架，套用官方文档类。首节 Introduction 说明背景、基线、缺口、贡献、技术难点和边界。默认 Our Contributions 与 Technical Overview。合并章节仍须保留核心证明，附录只放可跳读细节。

外投 policy 的 page_scope 默认 all。body 仅适用于从第 1 页连续阿拉伯数字编号、文献或附录另起页的模板。正文最后加入 `\typeout{CS-BODY-END=\thepage}`，紧接 clearpage 或 newpage 和文献或附录。核对编译日志中的边界、实际 PDF 总页数和独立视觉报告。abstract_words 使用空白分词。title_page 要求独立文件，仅进内部包。source_bundle 允许同时交付同目录 TeX 和 BibTeX，文件名也须经匿名复核。first_section 只用于官方要求的首节例外。

外投大纲每节另填 question、definitions、conclusion、references 与 evidence。文献引用为有效 S 编号。章节证据必须位于选中主张的传递依赖内，逐项包含该节的贡献编号。大纲审查者按实际证明检查这些映射，不依赖字段存在推断正确性。

契约 4 把首节的贡献编号、批准大纲的必读章节与成稿顺序一起核对。未知章节写法须先展开为可核查源码。public_links 按完整公开代码链接记录归属依据，未列入的可识别代码仓库地址仍阻止匿名放行。源码归档保留子目录。外投 finish 当天重查规则，policy_date 与独立复查文件共同入账。
