# 维护交接

本页记录仓库工作区。恢复单个研究项目请按[恢复次序](project-state.md#恢复次序)先核对 `verify`、`status`、`plan`。首次使用见[客户端设置](agent-setup.md)，专题见[研究手册](README.md)。

## 当前决策

- **事件兼容**。新事件写入 [contract 12](../tools/engine/state.py)，[加载器](../tools/storage.py)支持 1–12 和混合日志。上游证明依据变更会重开受影响的已验证子目标。旧事件按原版本重放，勿改写日志。详见[证明图与成本](state-tools.md#contract-12-证明图与成本)。
- **调度**。继续按 `plan.tasks` 和 `suggested_routes` 派发。[影子建议](research-rounds.md#影子调度)仅用于对照。
- **下一步**。正式启用前需用未曝光的分歧题和多轮任务复验，控制缓存条件，独立核查证明和关键假设。新模型调用须另获授权，旧试验额度不延续。

## 核查入口

| 任务 | 操作与判读 |
|---|---|
| 修改工作流 | 按[维护检查](../AGENTS.md#维护检查)运行测试，覆盖旧日志回放、新提交与拒绝路径。 |
| 恢复派发 | 先查[租约与回执](state-tools.md#contract-11-任务恢复与事件预演)。预览 `recover` 时省略 `--at`，避免重复派发。 |
| 比较成本 | 文件字节与耗时分开计量。[角色用量](state-tools.md#contract-12-证明图与成本)依赖回执，未报告的用量保持未知。 |
| 检查交付 | 核对[投稿规范](publication.md)、[模板来源](../venues/README.md)及[视觉报告](state-tools.md#contract-9-篇章与视觉检查)。`ready` 表示待作者审核。 |
