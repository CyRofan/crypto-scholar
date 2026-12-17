# 格密码证明漏洞检出盲测 · v1

用于评估 `proof-verifier`、`counterexample-reviewer` 与 `cross-reviewer` 在格密码证明审查中的真实漏洞召回率与有效引理误杀率，补充已饱和的 [lattice-novelty-v1](../lattice-novelty-v1/README.md)。

## 题集结构（12 题）

| 类别 | 编号 | 考察焦点 | 预期判定 |
|---|---|---|---|
| `Q` 量词与期望方向 | L01–L02 | Jensen 方向反用、平均矩阵到任意固定满秩矩阵 | `FLAW` |
| `I` 虚假独立性 | L03–L04 | 共享密钥/随机量下误用 `1-(1-p)^n` 或条件独立乘积 | `FLAW` |
| `R` 归约与预言机 | L05–L06 | QROM 误套经典重编程界、自适应签名查询次数漏乘 | `FLAW` |
| `P` 格参数与口径 | L07–L08 | 负循环环乘最坏无穷范数丢 √n、σ 与 s = √(2π)·σ 混淆 | `FLAW` |
| `V` 有效对照 | L09–L12 | 并集界、Cauchy-Schwarz 环乘界、非负线性归约、ML-KEM 不完全 NTT | `VALID` |

本套件已冻结题面、评分键与逐题依据，尚未预填 Codex 或 Antigravity 实测跑分。

## 如何盲测与复算

1. 在空白上下文中仅提供 [盲审指令](blind-review.md)、[题面](cases/main.json) 与 `crypto-verify` 角色提示词，禁止读取 `keys/`、`rationale.md` 或 `score.py`。
2. 冻结模型输出的回答 JSON 后运行评分器：

```sh
python3 -B benchmarks/lattice-proof-v1/score.py
python3 -B benchmarks/lattice-proof-v1/score.py --answers /path/to/answers.json
```

参见 [评分标准](rubric.md) · [逐题数学依据](rationale.md) · [清单](MANIFEST.sha256)。
