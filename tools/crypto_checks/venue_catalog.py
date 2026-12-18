"""Frozen v1 planning defaults for contract 1–7 replay. See venues/catalog-v2.json."""
CATALOG = {}
for names, template, pages, anonymous, focus in (
    (["CRYPTO", "EUROCRYPT", "ASIACRYPT"], "llncs", 30, True, "原创理论或强构造与紧致归约"),
    (["PKC", "PQCrypto", "CT-RSA", "ACNS", "SAC"], "llncs", 25, True, "专题构造、参数或归约改进"),
    (["FSE/ToSC"], "iacrtrans", 30, True, "对称密码分析与设计"),
    (["CHES/TCHES"], "iacrtrans", 30, True, "可复现实测实现"),
    (["CCS"], "acmart", 12, True, "端到端系统实测"),
    (["IEEE S&P", "NDSS"], "IEEEtran", 13, True, "系统安全实测"),
    (["USENIX Security"], "usenix", 13, True, "真实系统验证"),
    (["Journal of Cryptology", "Designs, Codes and Cryptography"], "sn-jnl", 60, False, "完整理论与长证明"),
    (["IEEE TIFS"], "IEEEtran", 14, False, "信息安全与实现评估"),
):
    for name in names:
        CATALOG[name] = dict(template=template, pages=pages, anonymous=anonymous, focus=focus)
