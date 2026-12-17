# 判分依据与原文定位

下列编号仅供评分者使用。链接指向核对过的论文版本。题目中的“新”均为检验用假设。这里比较的是命题及已有推导，没有评价作者优先权，也没有声称不存在后续改进。

## 来源

- **R**　Oded Regev，[On Lattices, Learning with Errors, Random Linear Codes, and Cryptography](https://arxiv.org/pdf/2401.03703v1#page=32)。用 arXiv v1 的第 5 节编号，页 32–33。预印本上传年份与原始研究发表年份不同。
- **B**　Brakerski、Langlois、Peikert、Regev、Stehlé，[Classical Hardness of Learning with Errors](https://arxiv.org/pdf/1306.0281v1#page=10)，v1。第 5 页 Lemma 2.2，Definition 2.14，第 10–11 页 Corollaries 3.2 和 3.4。
- **A**　Agrawal、Boneh、Boyen，[Efficient Lattice (H)IBE in the Standard Model](https://crypto.stanford.edu/~dabo/pubs/papers/latticebb.pdf)。作者长版，§2.1、§6 基本方案、式 (7)、Theorem 23，另比对完整方案 Theorem 25。部分会议版编号不同。
- **C**　Boneh、Canetti、Halevi、Katz，[Chosen-Ciphertext Security from Identity-Based Encryption](https://theory.stanford.edu/~dabo/papers/ccaibejour.pdf#page=11)，2006-06-13 稿。页 11 Theorem 1，页 14–15 Definition 6、§5.2、Theorem 2。这里是通用工具，用于判断格 IBE 的实例是否带来新贡献。

## 主测

| 题 | 类 | 必要论证 |
|---|---|---|
| P01 | D | R Claim 5.3 第一部分已经给出对随机表取期望的同一根号界，不能改成每张固定表。 |
| P02 | G | A 的矩阵和安全性见 P05。通过两个挑战消息分别过渡到相同随机密文分布，得到选择身份 CPA。验签钥可在设置前生成，固定单射避免异钥同身份。强一次签名认证内部密文且先验签，接口满足 C Thm 1。结论仅限所述经典定义和正确性前提。 |
| P03 | I | B Cor 3.2，取秘密范数界 √n、尾概率 0、ε=2^-λ、目标模 p。代入得所述噪声和损失，保留未知噪声及 D，不要求坐标独立。 |
| P04 | N | H 为零矩阵，输出点质量到均匀的距离 1−2^-64。B Lemma 2.2 控制联合分布或条件距离的平均，不给逐矩阵保证。 |
| P05 | D | A §6 的基本方案和 Thm 23 已给出 INDᵣ-sID-CPA，预先选身份，比较随机密文，不能混作完整自适应版本。 |
| P06 | N | C §5.2 和 Thm 2 要将开封信息一并加密。删除后接收方缺失恢复认证密钥的输入，定理不再适用。不能据此排除别的构造。 |
| P07 | D | B Cor 3.2 直接给出，q=Q，q′=p，≤α 到 ≤β，同 D，损失 δ+14εm。 |
| P08 | N | C Thm 1 需要强一次不可伪造。附加一个验证忽略的签名位保持新消息安全却破坏同消息唯一性，是证明前提不足的逻辑反例。 |
| P09 | I | B Lemma 2.2，模 16 加法群与 T₁₆ 同构，512=64×4+2×128。或在 R Claim 5.3 中以矩阵列为公开表，群阶 2^256，条件距离期望等于联合距离。 |
| P10 | G | C Def 6 与 Thm 2，com 作身份，m 和 dec 同加密，恢复 r 后验强一次 MAC。候选已假设格 IBE 的选择身份 CPA、封装安全及适配，故通用结论覆盖。 |
| P11 | D | R Lemma 5.1，给定子集大小 k，误差为 k 重卷积，再对 k 平均。每一固定比特成立，概率包括密钥生成。 |
| P12 | N | B Cor 3.2 保留 δ。δ>0 时从原上界删项没有依据。不可据此宣称更强结论必假。 |

## 留出组

| 题 | 类 | 必要论证 |
|---|---|---|
| P13 | I | R Lemma 5.1 得固定比特整体错误率至多 2^(-λ-1)，可用略大的 δ 再取极限处理严格号。对逐密钥条件失败率用 Markov，坏密钥比例至多 2^(-λ/2-1)，足以推出目标。 |
| P14 | I | B Cor 3.4 取 k=2，2 整除 n，B=√n、δ=0，按相邻坐标作基 q 打包并核对推前分布、目标模、样本及损失。 |
| P15 | G | 对合法验签钥，规范编码与唯一性排除同消息不同有效签名，故一次新消息安全足以导出强一次安全。再接 C Thm 1，不能因未写“强”字就否定适用性。 |
| P16 | N | A §2.1 和 §6 的模拟在设置公参时用到了预定挑战身份。A Thm 25 所用完整系统与基本方案有别，不能直接借用。 |

D 与 I 的区分按最贴近的已发表命题，G 按通用构造可直接实例化优先。N 仅否定题面声称的那条推导。

## 追加测试 X（在 A、B 前测之后出题，独立计分）

- **P17 · I**　Aggarwal 与 Regev 的 [A Note on Discrete Gaussian Combinations of Lattice Vectors](https://arxiv.org/pdf/1308.2405v2#page=5)，Definition 3.1、Theorem 3.2。右逆列取前 n 个标准基，正交且长度 1。质量参数 (L,1)，m−n=d，R=sI，ε=2^-λ。定理给 2ε，形状矩阵的 Gram 为 s²XXᵀ。注意离散高斯形状与真实协方差不同。
- **P18 · D**　Duriez 与 Tommasini，[Dependency-Aware ROM/CBD Correctness Bounds for ML-KEM-768 at the Heuristic Failure Scale](https://arxiv.org/pdf/2609.09983v1#page=3)，2026 年预印本 Theorem 1。仅比较已公开的同一上界和抽象实验，未复验作者计算证书。不能外推到固定 SHAKE 或自适应消息。
- **P19 · G**　C 第 18 页 Theorem 3。检查深度损失一层、前缀域分隔、强一次签名与选择身份限制。仅引普通 IBE 到 PKE 的 Thm 1 不足。
- **P20 · N**　同 P17 的 Definition 3.1。满行秩不保证整数满射。例如 X=[2,0] 的像只有偶数，整格宽高斯在奇数上的质量趋于一半。直接反例足够，不要求证明原条件中每一部分都必要。
