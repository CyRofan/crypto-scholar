"""Conservative revision triage. A lexical match cannot establish equivalence."""
import re
from collections import Counter

TERMS = {
    "quantifier": r"\b(?:all|some|any|only|except|every|exists|each|most|least)\b",
    "negation": r"\b(?:no|not|never|without|cannot|unless)\b",
    "model": r"\b(?:adaptive|selective|statistical|computational|trusted|assume|assumption|rom|qrom)\b",
    "measurement": r"\d+(?:\.\d+)?|%|×|\b(?:ms|ns|seconds?|percent|bits?|bytes?|times|cycles)\b",
    "structure": r"\\(?:begin|end|section|subsection|def|newcommand|renewcommand|providecommand|input|include)\b",
}


def classify(old, new, facets):
    if facets:
        return "structural_change", facets
    if old == new:
        return "format_only", []
    # Permit only ordinary interword space changes outside literals.
    def normalize(text):
        return re.sub(r"(?<=[A-Za-z]) {2,}(?=[A-Za-z])", " ", text)

    # Remove only identical, simple numeric definitions before testing for opaque macros.
    numeric = re.compile(r"\\newcommand\{\\[A-Za-z]+(?:Baseline|Value|Change)\}\{(?:-?\d+(?:\.\d+)?(?:\\%)?|N/A)\}")
    if numeric.findall(old) != numeric.findall(new):
        return "structural_change", ["macro_definition"]
    opaque = r"\\(?:def|newcommand|renewcommand|providecommand|verb|begin\{(?:verbatim|lstlisting|minted))"
    if not re.search(opaque, numeric.sub("", old + new)):
        if normalize(old) == normalize(new):
            return "format_only", []
        # Narrow copy-edit allowlist. Never infer safety from absence of keywords.
        def polish(text):
            return re.sub(r"(?<=[}.])(?:In this (?:paper|work), |Here, )we\b", "We", text)

        if polish(old) == polish(new):
            return "prose_only", []
    reasons = [name for name, pattern in TERMS.items()
               if Counter(re.findall(pattern, old, re.I)) != Counter(re.findall(pattern, new, re.I))]
    if "structure" in reasons:
        return "structural_change", reasons
    if "measurement" in reasons:
        return "evidence_change", reasons
    return "technical_text", reasons or ["unclassified_text"]
