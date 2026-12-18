"""Compare declared contracts. No inference about unrecorded proof steps."""
from .core import check_contract_compatibility, fields, identifier, require, string, strings


def validate_scope(scope):
    fields(scope, "parameters quantifiers symbols exceptions sources")
    for field in ("parameters", "symbols", "quantifiers"):
        require(isinstance(scope[field], dict), f"{field} 须为对象")
        for key, value in scope[field].items():
            string(key, field)
            if field == "parameters":
                require(isinstance(value, list) and len(value) == 2 and all(type(n) is int for n in value)
                        and value[0] <= value[1], f"{key} 须为整数闭区间")
            elif field == "quantifiers":
                require(value in ("forall", "exists"), f"{key} 量词无效")
            else:
                string(value, key)
    strings(scope["exceptions"], "exceptions")
    for key in strings(scope["sources"], "sources"):
        identifier(key, "S")


def scope_conflicts(scope, dependency, key):
    issues = []
    for name, (lo, hi) in dependency["parameters"].items():
        bounds = scope["parameters"].get(name)
        if not bounds or bounds[0] < lo or bounds[1] > hi:
            issues.append(f"{key}: 参数 {name} 超出适用范围或未声明")
    for field in ("quantifiers", "symbols"):
        for name, value in dependency[field].items():
            if scope[field].get(name) != value:
                issues.append(f"{key}: {field}.{name} 缺失或不一致")
    for field in ("exceptions", "sources"):
        missing = set(dependency[field]) - set(scope[field])
        if missing:
            issues.append(f"{key}: {field} 漏报 {sorted(missing)}")
    return issues


def audit_assumptions(nodes, targets=None):
    registry, issues, warnings = {}, [], []
    for key in sorted(nodes if targets is None else targets):
        node = nodes[key]
        if key[0] not in "LC" or node.get("withdrawn"):
            continue
        deps, pending = set(), list(node["deps"])
        while pending:
            dep = pending.pop()
            if dep in deps:
                continue
            deps.add(dep)
            if dep not in nodes or nodes[dep].get("withdrawn"):
                issues.append(f"{key}: 依赖失效 {dep}")
            else:
                pending.extend(nodes[dep].get("deps", []))
        cc, scope = node.get("crypto_contract"), node.get("applicability")
        if scope is not None:
            validate_scope(scope)
            require(cc and set(scope["sources"]) <= deps, f"{key}: 适用范围须绑定契约及来源依赖")
        if not cc or scope is None:
            warnings.append(f"{key}: 契约或适用范围未登记，需独立核对")
        typed = [(k, nodes[k]["crypto_contract"]) for k in sorted(deps)
                 if k in nodes and nodes[k].get("crypto_contract")]
        if typed and not cc:
            issues.append(f"{key}: 不得省略依赖契约")
        if cc:
            issues.extend(f"{key}: {msg}" for msg in check_contract_compatibility(cc, typed))
        for dep, contract in typed:
            other = nodes[dep].get("applicability")
            if other is not None:
                if scope is None:
                    issues.append(f"{key}: 缺少 {dep} 的适用范围")
                else:
                    issues.extend(f"{key}: {msg}" for msg in scope_conflicts(scope, other, dep))
            if cc and cc["model"] != contract["model"]:
                warnings.append(f"{key}: 与 {dep} 模型不同，独立核对转换依据")
        stem = key.split("@")[0]
        previous = max((k for k in nodes if k.split("@")[0] == stem
                        and int(k.split("@")[1]) < int(key.split("@")[1])),
                       key=lambda k: int(k.split("@")[1]), default=None)
        changes = [f for f in ("crypto_contract", "applicability") if previous and
                   nodes[previous].get(f) != node.get(f)]
        if changes:
            warnings.append(f"{key}: 相对 {previous} 变化 {changes}")
        registry[key] = dict(contract=cc, applicability=scope, previous=previous, changes=changes,
                             status="independently_reviewed" if node.get("verification") or node.get("round")
                             else "unknown", dependencies=sorted(deps))
    return dict(ok=not issues, issues=issues, warnings=warnings, registry=registry,
                scope="结构一致性检查，未判定数学正确性")
