# 领域画像与细分方向适配手册

本手册用于把用户提示词中指定的大方向或更细方向映射到具体的检索路径、必查清单、确定性工具与候选发表场所。一个项目可通过 `scope.profiles` 同时选用多个画像以覆盖交叉方向，并用 `scope.checklists` 追加更细子方向的专项必查项。

## 1　内置领域画像

| 画像键 (`profiles`) | 覆盖范围示例 | 核心必查细节 | 推荐只读工具 |
|---|---|---|---|
| `lattice` | 格基 PKE/KEM、签名、IBE/ABE、LWE/MLWE/RLWE/SIS/NTRU、格密码分析 | 完整执行[格密码专项规范](lattice-cryptography.md)：假设变体与分布、环/模秩/范数、离散高斯口径、平滑参数与拒绝采样、逐步噪声与尾界、参数交集 | `bound`、`lattice`（`ring_ntt`/`gaussian`/`convolution`/`smoothing`/`rejection_sampling`/`core_svp`）、`crypto`（`renyi`、`game_hop`） |
| `public-key` | 经典数论、椭圆曲线、双线性配对、编码（Code-based）、同源（Isogeny）、多变量（MQ）公钥密码 | 群/域素性与余因子、子群攻击与配对嵌入度、译码失败率与重量分布、同源度数平滑性与结束环假设、代数求解复杂度口径 | `bound`、`crypto`（`field_group`、`game_hop`） |
| `symmetric` | 分组/流密码、哈希/海绵/置换、AEAD/MAC、对称密码分析与可证明模式 | 差分/线性/积分/代数轨迹独立性、弱密钥与关联密钥条件、数据/时间/内存与查询上限、生日界与海绵容量 $c/2$、理想模型适用范围与非平凡攻击判据 | `bound`、`crypto`（`birthday`、`symmetric_attack`、`game_hop`） |
| `zk` | 零知识证明、SNARK/STARK、IOP、折叠方案（Folding）、承诺方案与可验证计算 | 完备性/可靠性/知识提取器运行时间与重绕损失、挑战域大小与 Schwartz-Zippel 误差、FFT/FRI 的 2-adic 阶、折叠范数增长与多轮 Fiat-Shamir 轮间可靠性、透明性或 SRS 信任假设 | `bound`、`crypto`（`field_group`、`soundness`、`folding`、`game_hop`）、`formal` |
| `mpc-protocols` | 多方安全计算、门限密码、OT/PSI、密钥交换/PAKE、共识密码与 UC 协议 | 敌手模型（半诚实/隐蔽/恶意）、腐败门槛与活性（$f < t \le n-f$）、轮数与通信复杂度、仿真器提取/延迟输出与并发可组合性、诚实多数与广播信道假设 | `bound`、`crypto`（`threshold`、`game_hop`）、`formal` |
| `fhe-advanced` | 全同态加密（BGV/BFV/CKKS/TFHE）、自举、函数加密、混淆、PIR 与属性基原语 | 噪声/精度增长与自举刷新界、重线性化与循环安全假设、近似计算（如 CKKS）中的 IND-CPA$^D$ 泄露风险、密文扩展率与明文空间约束 | `bound`、`lattice`、`crypto`（`renyi`、`game_hop`） |
| `implementation` | 侧信道、故障注入、掩码与抗泄露、常量时间与硬件/软硬件协同实现安全 | 泄露/探测模型（$t$-probing、noisy leakage 等）、独立性假设与物理耦合（毛刺/过渡泄露）、编译优化引入的非常量时间路径、测试向量与实测复现环境 | `bound`、`crypto`、`formal` |
| `foundations` | 密码学基础理论、黑盒分离、复杂度下界、量子密码（QROM/量子通信）与形式化验证 | 预言机/黑盒模型边界、量词顺序与非一致敌手、归约效率与查询下界、量子态塌缩与重编程引理、形式化证明公理集与模型保真度 | `bound`、`crypto`（`game_hop`、`renyi`）、`formal` |
| `custom` | 任意更细子方向、新兴交叉方向或上述未细分专题 | 结合最接近的 1–2 个基础画像，按第 2 节从基线文献提炼 2–6 条专项必查项写入 `scope.checklists` | 按方向选用 `bound`、`crypto`、`lattice`、`formal` |

## 2　如何处理更细方向与交叉方向

当用户在提示词中给出了更细方向（例如“折叠方案的多实例递归验证开销”“面向 Poseidon2 的代数密码分析”“基于格的门限盲签名”“抗量子 PAKE 协议”）时，协调器按以下四步配置项目 `scope`：

1. **拆分层次**：用 `domain` 记大方向，用 `focus` 原样保留更细方向，用 `constraints` 记显式限定或排除（如“仅理论归约，不做 GPU 实现”“排除依赖不可证启发式假设的方案”）。
2. **组合画像**：在 `profiles` 中列出所有涉及的画像键。例如“基于格的门限盲签名”选 `["lattice", "mpc-protocols"]`；“ZK 友好对称哈希的代数分析”选 `["symmetric", "zk"]`；“基于同源的门限签名”选 `["public-key", "mpc-protocols"]`。
3. **提炼专项必查项**：基于用户方向和首轮基线文献，把该细分方向最易出错的 2–6 项写入 `checklists`（如“折叠随机线性组合的范数/误差增长”“Gröbner 基正则度估计是否依赖半正则假设”“多方并发会话中的签名预计算重放”）。工具 `pack` 会将这些必查项自动注入全部独立角色的任务包。
4. **查新双路径去标签**：在[五层查新](novelty-review.md)中，主题路径按 `focus` 与 `domain` 精确检索，工具路径刻意去掉子方向限定词（如去掉“lattice”“folding”“Poseidon”“isogeny”），检索一般编译器、通用变换、跨原语下界和已知勘误。

## 3　按方向扩展候选投稿池提示

以下仅作为选题与正式定位的起始检索线索，不构成排名，也不代表当前开放或符合政策；正式定位必须按[投稿规范](publication.md)核实当届官方页面。

- **综合与基础理论**：CRYPTO、EUROCRYPT、ASIACRYPT、TCC、Journal of Cryptology、Designs, Codes and Cryptography；偏理论下界/分离另核对 FOCS、STOC、ITCS。
- **公钥与后量子**：PKC、PQCrypto、CT-RSA、SCN、ACNS、CANS、ProvSec、SAC、AFRICACRYPT、INDOCRYPT、LATINCRYPT。
- **对称密码设计与分析**：FSE / ToSC、SAC，以及 CRYPTO / EUROCRYPT / ASIACRYPT 对称方向。
- **零知识、协议与系统安全**：CRYPTO / EUROCRYPT / ASIACRYPT / TCC / PKC，以及偏协议与应用的 CCS、IEEE S&P、USENIX Security、NDSS、PoPETs。
- **实现安全与形式化验证**：CHES / TCHES、CSF、EuroS&P、HOST、COSADE，以及顶会相关专题。
