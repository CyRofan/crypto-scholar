# 维护交接

本页说明仓库工作区，单个研究项目按[项目状态](project-state.md#恢复次序)交接。首次使用见[客户端设置](agent-setup.md)，按任务查[研究手册](README.md)。

## 从哪里开始

| 任务 | 入口 | 先核对 |
|---|---|---|
| 维护状态机 | [事件与恢复](state-tools.md#contract-11-任务恢复与事件预演) · [架构](architecture.md) | [当前写入版本](../tools/engine/state.py)与[回放范围](../tools/storage.py)，不得修改旧日志 |
| 接手续跑 | [回执与恢复](research-rounds.md#回执与恢复) · [任务补件](state-tools.md#逐项补件) | 先看 verify、status、plan，再核对租约和已有回执。仅预览 recover 时省略 --at |
| 检查稿件 | [投稿规范](publication.md) · [模板来源](../venues/README.md) · [视觉报告](state-tools.md#contract-9-篇章与视觉检查) | 区分目标草稿和已核实外投政策。ready 只表示待作者审核 |
| 比较改动 | [性能基准](../tests/benchmarks/README.md) · [合成评测](../evaluations/README.md) | 分开记录文件字节、墙钟时间、真实模型回执和判定质量 |

## 2026-12-18 工作区验证记录

本次验证覆盖 M1–M11。写入 contract 11，历史夹具覆盖 1–10 及混合版本。该记录不代表已发布版本。复查时先看 Git 差异，再按[项目指令](../AGENTS.md#维护检查)运行检查。

- Python 3.14.2 上常规测试 72 项通过。Python 3.9 仅做语法解析。Windows 上没有 python3 时使用 python。Claude 技能在 Git 索引中为符号链接，本机检出为文本，见[排障](agent-setup.md#排查技能发现问题)。
- 沙箱内 MiKTeX 无法初始化，完整测试发现会显示跳过一个集成测试类。在配置可用的环境单独运行 [6 项真实编译集成测试](../tests/integration/test_publication.py) 已通过。doctor 可在 Tectonic 缺离线缓存时回退到 pdfLaTeX。
- [工具手册主线](state-tools.md#选题签发与结算)使用临时合成夹具和模拟 PDF 元数据，逐条提交 35 个事件，最终 verify 通过。示例不构成研究结果或用户授权。
- [独立评测 v1](../evaluations/reports/v1-001.json) 符合预期 59/60，35 个负例无错误放行，25 个正例中有 1 项分歧。venue-05 的首选为 SAC，参考答案为 FSE/ToSC。按[评分口径](../evaluations/rubrics/README.md)保留该分歧，运行器因此退出 1。复测另存新文件，不覆盖原报告或向受测者传入答案。
- 以上均为工具验证。合成评测未调用模型，不能据此推断真实研究质量、录用概率或端到端 Token 节省。
