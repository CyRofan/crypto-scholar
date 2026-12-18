
独立 visual-reviewer 使用 fast 档，读取 preflight-manuscript.visual_priority_pages。只对清单页逐页用 pdftoppm -f N -l N 渲染并读图，检查标题、图表、公式、裁切、尾页与留白。异常扩展邻页，页码不可信或无法定位时全检。--visual-limit 默认 6，仅限制补充抽页，不截断必检页。记录实查页和问题，禁止将抽检报告为全检。

核对 PDF 摘要。报告前两行写 PDF-SHA256: 实际小写摘要 和 Pages: 实查页码（从 1 开始，逗号分隔）。逐页列出检查结果和需要扩查的邻页。不推测未读页的结论。
