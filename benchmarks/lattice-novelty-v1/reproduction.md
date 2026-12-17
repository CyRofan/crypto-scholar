# 复现与隔离

## 复算已保存的回答

在项目根目录运行。第一条命令只读评分文件和已冻结的作答，第二条同时测试状态工具与查新拦截规则。两者都不调用模型。

```sh
python3 -B benchmarks/lattice-novelty-v1/score.py
python3 -B -m unittest discover -s tests -v
```

- `results/baseline` 与 `results/revised` 各保存回答和当时所用的查新提示词、规范快照。每份原始作答 JSON 对应一次独立上下文，未拼接最佳答案。所有组均使用相同的 crypto-verify 入口。评分脚本、题目和键分开存放。
- `by_class` 中的二元组为命中数和该类题数。`covered/positives` 允许将直接结果与隐含推论互相混淆，仅判断有没有识别出已有覆盖。`false_cover/controls` 统计 N 被误判成 D、I、G。`exact_with_evidence` 还要求评分者确认必要证据。核对范围见[评分说明](rubric.md)和[逐题推导](rationale.md)。
- 人工规则由本次协调模型按原文执行，`evidence-grades.json` 保存判定。程序不会自己确认文献的数学内容。复核时可直接对照原始回答。引用中有镜像和不同版本，页码偏移时按定理及命题内容对齐。不把附带陈述当作已核验的额外研究结论。

原始[评分说明](rubric.md)中的 `protocol.md` 对应当前的 [blind-review.md](blind-review.md)。A、B 为主测，H 为留出，X 是后来单独冻结的扩展组。评分说明和快照均保留历史文本。

## 新一轮盲测

给每组单独创建不继承本会话的空白上下文。最严谨的方法是复制允许的材料到隔离工作区，不复制评分文件、过往回答或本文。对于本次使用过的组，新一轮只能作为回归。若评估新的泛化能力，请另外出题并提前冻结评分标准。

1. 仅提供[统一指令](blind-review.md)、一组题面、所选版本的 `reviewer-prompt.txt` 与 `novelty-rules.txt`（在隔离区中分别放到 `prompts/discovery/novelty-reviewer.md` 和 `docs/novelty-review.md`，快照内保留历史路径，不跟随外部引用），以及项目中的 crypto-verify 入口。禁止通过列目录、历史和其他文件读取答案。允许公开原文检索。
2. 每组要求返回单个 JSON 数组，按题面文件名保存到独立目录。A、B 各 6 题，保存为 `main-a.json`、`main-b.json`。X、H 各 4 题，保存为 `extension.json`、`holdout.json`。评分器也接受旧版外部答案文件名 A.json、B.json、X.json、H.json。冻结所有回答之后由另一上下文评分。不得将前测结果发给后测。
3. 用下面命令复算标签。外部回答没有人工证据判定，因此不会自动产生证据合格率。重复编号和错组报错，缺答按 U 计入分母。

```sh
python3 -B benchmarks/lattice-novelty-v1/score.py --answers /path/to/answers
python3 -B benchmarks/lattice-novelty-v1/score.py --answers /path/to/answers --extension
python3 -B benchmarks/lattice-novelty-v1/score.py --answers /path/to/answers --holdout
```

## 如何区分两类验证

开放检索测的是模型能否找出适用原文并判定覆盖。回归测试中另把 11 个已知覆盖样本的路径标成 full，再故意写成 clear，检查程序是否拒绝。这只测结构化记录自相矛盾的拦截能力，不能把 11 次拒绝算入盲测命中。
