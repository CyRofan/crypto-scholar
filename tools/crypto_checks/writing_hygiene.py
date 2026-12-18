"""Deterministic prose checks. Input is comment-stripped TeX, keyed by path."""
import re

BLOCK = (
    r"HTTP\s+(?:403|404|429)\b|rate-limited|automated retrieval|web scraping",
    r"should be manually verified by the authors|prior to external conference submission|by human authors|before external submission",
    r"\bok\s*=\s*(?:\\mathsf\{)?true\b|\bvacuous\s*=\s*(?:\\mathsf\{)?false\b|CryptoScholar|harness\.py|\b[CLXSM]\d{2}@\d+\b",
    r"strictly non-(?:negative|positive)",
    r"(?:speedup|accelerates?|faster)\s*(?:of|by)?\s*\$?[-−–]\s*\d|[-−–]\s*\d+(?:\.\d+)?%\\?\$?\s+(?:verification\s+|signing\s+)?speedup",
    r"\b(?:divmod\(|itertools\.|json\.loads|pytest\b)",
    r"collision-free notation|de-duplicated symbols|honest limitations|Standard Model vs\. ROM Discipline",
)
PROMO = (r"Surprisingly,|Crucially,|unlocks\b|sharp structural dichotomy|decomposes cleanly|"
         r"100% identical|We resolved\b|0-byte\s*/\s*0-hash deviation")


def de_ai_hygiene(files):
    issues, warnings = [], []
    promo, dashes, words = [], [], 0
    for path, raw in files.items():
        body = raw.replace(r"\%", "%")
        words += len(re.findall(r"\b\w+\b", body))

        def location(pos, reason):
            line = body.count("\n", 0, pos) + 1
            return f"{path}:{line}: {reason}"

        for pattern in BLOCK:
            for m in re.finditer(pattern.replace(" ", r"\s+"), body, re.I):
                issues.append(location(m.start(), "正文疑似泄漏或语义错误 " + m[0]))
        for env in re.finditer(r"\\begin\{(proof|theorem|lemma|corollary)\*?\}(.*?)\\end\{\1\*?\}", body, re.S):
            for m in re.finditer(r"(?<![\\\d)}\]])(?<!\b[a-zA-Z])!", env[2]):
                issues.append(location(env.start(2) + m.start(), "证明中出现感叹号"))
        for pattern, why in (
            (r"\\(?:sub)?section\*?\{[^}]*\b(?:Theorem|Lemma|Corollary|Proposition)\s+\d+", "标题硬编码编号"),
            (r"-0\.0+%|\$-\s*0\.0+(?!\d)", "负零"),
            (r"\d+\.\d{4,}%", "百分比精度过高"),
        ):
            warnings.extend(location(m.start(), why) for m in re.finditer(pattern, body, re.I))
        promo.extend(location(m.start(), "营销套话 " + m[0]) for m in re.finditer(PROMO, body, re.I))
        dashes.extend(location(m.start(), "破折号过密") for m in re.finditer("---", body))
        for m in re.finditer(r"\\begin\{abstract\}(.*?)\\end\{abstract\}|\\section\*?\{Conclusions?\}(.*?)(?=\\section|\Z)", body, re.I | re.S):
            section = m.lastindex
            content = m[section]
            if section == 1:
                tokens = list(re.finditer(r"\b\w+\b", content))
                if len(tokens) > 260:
                    warnings.append(location(m.start(1) + tokens[260].start(), "摘要超过 260 词"))
                if content.count("---") > 2:
                    warnings.append(location(m.start(1) + content.rfind("---"), "摘要破折号过密"))
            decimals = list(re.finditer(r"\d+\.\d{4,}", content))
            if len(decimals) >= 2:
                warnings.append(location(m.start(section) + decimals[1].start(), "摘要或结论小数精度过高"))
    if len(promo) >= 2:
        warnings.extend(promo)
    if len(dashes) * 1000 > 4 * words:
        warnings.extend(dashes)
    return issues, warnings
