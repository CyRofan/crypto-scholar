"""Aggregate independently collected blind outcomes and paired workload records."""

from statistics import mean


def summarize(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("需要至少一条独立观测")
    seen = set()
    groups = {}
    for row in rows:
        key = (row["case"], row["attempt"])
        if key in seen or not all(key):
            raise ValueError("缺少或重复的题面及尝试编号")
        seen.add(key)
        reviewers = row["reviewers"]
        if not reviewers or not all(reviewer and reviewer != row["author"] for reviewer in reviewers):
            raise ValueError("缺少独立评审")
        if len(set(reviewers)) != len(reviewers) or row["blind"] is not True:
            raise ValueError("上下文重复或未盲审")
        if type(row["qualified"]) is not bool:
            raise ValueError("缺少独立质量结论")
        for key in ("seconds", "tokens", "cached_tokens", "reasoning_tokens"):
            if row.get(key) is not None and (type(row[key]) is not int or row[key] < 0):
                raise ValueError("用量须为非负整数或 null")
        for field in ("writing", "coverage", "duplicates", "false_recommendations", "empty_reasonable"):
            value = row.get(field)
            if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1):
                raise ValueError("指标须为 0 到 1 的比例或 null")
        groups.setdefault(row["policy"], []).append(row)
    result = {}
    for policy, items in groups.items():
        passed = sum(x["qualified"] for x in items)
        quality = dict(attempts=len(items), qualified=passed, completion=passed / len(items))
        usage = {}
        for field in ("writing", "coverage", "duplicates", "false_recommendations", "empty_reasonable"):
            values = [x[field] for x in items if x.get(field) is not None]
            quality[field] = dict(n=len(values), mean=mean(values) if values else None)
        for field in ("tokens", "seconds", "cached_tokens", "reasoning_tokens"):
            values = [x[field] for x in items if x.get(field) is not None]
            total = sum(values) if len(values) == len(items) else None
            usage[field] = dict(
                n=len(values),
                total=total,
                per_qualified=total / passed if total is not None and passed else None,
            )
        result[policy] = dict(quality=quality, usage=usage)
    return result
