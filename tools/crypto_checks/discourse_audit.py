"""Advisory English prose checks over comment-stripped TeX, in inclusion order."""
import re
from collections import defaultdict
from pathlib import Path

SECTION = re.compile(r"\\(?:begin\{abstract\}|end\{abstract\}|section\*?\s*(?:\[[^]]*\])?\{([^{}]+)\}|(?:input|include)\s*\{([^{}]+)\})")
SKIP = re.compile(r"\\begin\{(table|figure|verbatim|lstlisting|equation|align|algorithm|tabular)\*?\}.*?\\end\{\1\*?\}|\\\[.*?\\\]|\$\$.*?\$\$", re.S)
WORDS = re.compile(r"[a-z]+(?:-[a-z]+)*", re.I)
COMMON = {"PDF", "CPU", "GPU", "URL", "DOI", "IEEE", "ACM", "IACR", "US", "UK", "EU", "ID", "API"}
VAGUE = re.compile(r"\b(?:we (?:make|offer) (?:several |a )?(?:novel |important |significant )*contributions?|our (?:main )?contribution is (?:novel|significant|important)|we (?:significantly )?advance the state of the art)\b", re.I)


def _chunks(files):
    visited = set()
    section = "preamble"

    def visit(path):
        nonlocal section
        if path in visited or path not in files:
            return
        visited.add(path)
        body = SKIP.sub(lambda m: "\n"*m[0].count("\n")+" ", files[path])
        start = 0
        for m in SECTION.finditer(body):
            yield path, body.count("\n", 0, start)+1, section, body[start:m.start()]
            start = m.end()
            if m[2]:
                child = m[2].strip()
                yield from visit((Path(path).parent / (child if child.endswith(".tex") else child+".tex")).as_posix())
            else:
                section = m[1].casefold() if m[1] else ("abstract" if "begin" in m[0] else "preamble")
        yield path, body.count("\n", 0, start)+1, section, body[start:]

    for name in files:
        yield from visit(name)


def discourse_audit(files):
    findings, emitted = [], set()
    phrases, numbers, starters = defaultdict(dict), defaultdict(dict), defaultdict(list)
    definitions, terms, paragraphs = {}, {}, defaultdict(list)
    known = set(COMMON)

    def flag(code, loc, message):
        if (code, loc) not in emitted:
            findings.append(f"{loc}: [{code}] {message}")
            emitted.add((code, loc))

    for path, first, section, chunk in _chunks(files):
        known.update(re.findall(r"\\newacronym\{[^}]+\}\{([A-Z0-9]+)\}", chunk))
        for block in re.finditer(r"\S.*?(?=\n\s*\n|\Z)", chunk, re.S):
            raw = block[0]
            line = first + chunk.count("\n", 0, block.start())
            loc = f"{path}:{line}"
            for m in re.finditer(r"\$([^$\n]{1,24})\$\s+(?:denotes|represents|stands for)\s+([^.;,\n]+)", raw):
                symbol, meaning = m[1], " ".join(m[2].casefold().split())
                if symbol in definitions and definitions[symbol][0] != meaning:
                    flag("symbol", loc, f"{symbol} 定义与 {definitions[symbol][1]} 不同，核对作用域")
                definitions[symbol] = (meaning, loc)
            text = re.sub(r"\\(?:cite\w*|label|ref|input|bibliography|bibliographystyle|begin|end)\{[^{}]*\}|\$[^$\n]*\$|\\[a-zA-Z]+", " ", raw)
            text = " ".join(text.replace(r"\%", "%").split())
            for m in re.finditer(r"\b[A-Z][A-Z0-9]{1,9}\b", text):
                token = m[0]
                if token not in known:
                    before = text[:m.start()]
                    if not (before.endswith("(") and len(WORDS.findall(before)) >= 2 or
                            text[m.end():].startswith(" (") and re.match(r" \([a-zA-Z -]{5,}\)", text[m.end():])):
                        flag("acronym", loc, f"首次出现的缩写 {token} 未见展开")
                    known.add(token)
            for m in re.finditer(r"\b(?:[a-z]+-(?:key|based|time|party|secure|quantum)|public key|post quantum|constant time|multi party)\b", text, re.I):
                term = m[0].casefold()
                canonical = term.replace("-", " ")
                if canonical in terms and terms[canonical] != term:
                    flag("term", loc, f"术语写法不一致 {terms[canonical]} / {term}")
                terms[canonical] = term
            words = WORDS.findall(text.casefold())
            if len(words) >= 18:
                paragraphs[section].append((set(zip(words, words[1:], words[2:])), loc))
            for i in range(len(words)-7):
                phrase = tuple(words[i:i+8])
                places = phrases[phrase]
                places.setdefault(section, loc)
                if len(places) >= 3:
                    flag("phrase", loc, f"跨节重复措辞 {' '.join(phrase)}")
                if section.startswith("conclusion") and "abstract" in places:
                    flag("abstract-echo", loc, f"与摘要 {places['abstract']} 连续八词重合")
            for m in re.finditer(r"\b\d+(?:\.\d+)?\s*(?:%|×|bits?\b|bytes?\b|ms\b|times\b)", text, re.I):
                value = m[0].casefold().replace(" ", "")
                context = set(WORDS.findall(text[max(0, m.start()-48):m.end()+48].casefold()))
                context -= {"the","and","for","our","with","from","that","this","are","was","bits","bytes","ms"}
                for word in sorted(w for w in context if len(w) >= 4):
                    hits = numbers[value, word]
                    hits.setdefault(section, loc)
                    if len(hits) >= 3:
                        flag("number", loc, f"{value} 与 {word} 跨节反复出现")
            for sentence in re.split(r"(?<=[.!?])\s+", text):
                tokens = WORDS.findall(sentence.casefold())
                if VAGUE.search(sentence) and len(tokens) <= 12 and not re.search(r"\d|:|\bby\b", sentence):
                    flag("vague", loc, "贡献陈述缺少明确对象或依据")
                if len(tokens) >= 5:
                    hits = starters[section, tuple(tokens[:3])]
                    hits.append(loc)
                    if len(hits) == 3:
                        flag("opening", loc, f"本节三次使用相同句首 {' '.join(tokens[:3])}")
    for heading, blocks in paragraphs.items():
        if "related work" in heading:
            for grams, loc in blocks:
                for intro, origin in paragraphs["introduction"]:
                    if len(intro & grams) >= .65 * len(intro | grams):
                        flag("paragraph", loc, f"段落与引言 {origin} 高度相似")
                        break
    return findings
