"""Strict parsing and trace resolution for a version 1 verification packet."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

import yaml

MAX_FILE = 256 * 1024
CHECK_ID = r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+"
LABEL = r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,199}"
FEATURE = r"[A-Z][A-Z0-9]*-[1-9][0-9]*"
DIGEST = r"sha256:[a-f0-9]{64}"
GIT_SHA = r"(?:[a-f0-9]{40}|[a-f0-9]{64})"
RISK = ("low", "medium", "high")
PACKET_FILES = {"spec": "spec.md", "plan": "plan.md", "tasks": "tasks.md", "contract": "verification.yaml"}


class Invalid(ValueError):
    """A verification input cannot be evaluated."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def object_fields(value, required, where, optional=()):
    require(type(value) is dict, f"{where} must be an object")
    require(
        set(required) <= set(value) <= set(required) | set(optional),
        f"{where} has missing or unknown fields",
    )
    return value


def sequence(value, where, allow_empty=False):
    require(
        type(value) is list and (allow_empty or value) and len(value) <= 1024,
        f"{where} must be a bounded {'list' if allow_empty else 'nonempty list'}",
    )
    return value


def match(value, pattern, where):
    require(type(value) is str and re.fullmatch(pattern, value) is not None, f"invalid {where}")
    return value


def text(value, where):
    require(type(value) is str and 0 < len(value.strip()) <= 4096, f"invalid {where}")
    return value


def version(value, where):
    require(type(value) is int and value == 1, f"{where} must be 1")


def index(values, key, where):
    result = {}
    for value in values:
        identifier = key(value)
        require(identifier not in result, f"duplicate {where}: {identifier}")
        result[identifier] = value
    return result


def labels(values, pattern, where, allow_empty=False):
    return set(index(sequence(values, where, allow_empty), lambda item: match(item, pattern, where), where))


def read_file(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), f"expected regular verification input: {path}")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    require(bool(data) and len(data) <= MAX_FILE, f"invalid verification input size: {path}")
    return data


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def _json_object(pairs):
    return {key: pair[1] for key, pair in index(pairs, lambda pair: pair[0], "JSON key").items()}


def _invalid_json_number(value):
    raise Invalid(f"invalid JSON number: {value}")


def read_json(path):
    return parse_json(read_file(path))


def parse_json(data):
    require(type(data) is bytes and 0 < len(data) <= MAX_FILE, "invalid JSON input size")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_json_object, parse_constant=_invalid_json_number)
    except (ValueError, RecursionError) as error:
        raise Invalid(f"invalid JSON: {error}") from error


class ContractLoader(yaml.SafeLoader):
    """Limit YAML to unambiguous data and canonical primitive spellings."""

    yaml_implicit_resolvers = {}

    def __init__(self, stream):
        super().__init__(stream)
        self.depth = 0

    def compose_node(self, parent, node_index):
        event = self.peek_event()
        require(
            not isinstance(event, yaml.AliasEvent) and getattr(event, "anchor", None) is None,
            "YAML aliases and anchors are forbidden",
        )
        require(getattr(event, "tag", None) is None, "explicit YAML tags are forbidden")
        self.depth += 1
        require(self.depth <= 12, "contract YAML exceeds maximum depth")
        try:
            return super().compose_node(parent, node_index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        pairs = self.construct_pairs(node, deep=deep)
        for key, _ in pairs:
            require(type(key) is str and key != "<<", "YAML mapping keys must be strings")
        return {key: pair[1] for key, pair in index(pairs, lambda pair: pair[0], "YAML key").items()}


ContractLoader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), list("tf"))
ContractLoader.add_implicit_resolver("tag:yaml.org,2002:int", re.compile(r"^(?:0|[1-9][0-9]*)$"), list("0123456789"))


def parse_contract(data):
    require(type(data) is bytes and 0 < len(data) <= MAX_FILE, "invalid YAML input size")
    try:
        return yaml.load(data.decode("utf-8"), Loader=ContractLoader)
    except (yaml.YAMLError, ValueError, RecursionError) as error:
        raise Invalid(f"invalid contract YAML: {error}") from error


@dataclass(frozen=True)
class Check:
    oracle: str
    negative_control: str
    discovery: frozenset[str]


@dataclass(frozen=True)
class Contract:
    feature: str
    risk: str
    profile: str
    inputs: tuple[tuple[str, str], ...]
    registry_digest: str
    baseline: frozenset[str]
    required_by_risk: tuple[frozenset[str], ...]
    checks: tuple[tuple[str, Check], ...]
    required: frozenset[str]
    trace: tuple[dict, ...]
    require_model: bool


def _registry(data):
    registry = object_fields(parse_json(data), ("schema_version", "checks", "profiles"), "registry")
    version(registry["schema_version"], "registry schema")
    require(type(registry["checks"]) is dict and registry["checks"], "registry checks must be an object")
    checks = {}
    for identifier, record in registry["checks"].items():
        match(identifier, CHECK_ID, "registered check ID")
        object_fields(record, ("oracle", "negative_control", "discovery"), identifier)
        checks[identifier] = Check(
            match(record["oracle"], LABEL, f"{identifier} oracle"),
            text(record["negative_control"], f"{identifier} negative control"),
            frozenset(labels(record["discovery"], LABEL, f"{identifier} discovery")),
        )
    require(type(registry["profiles"]) is dict and registry["profiles"], "registry profiles must be an object")
    profiles = {}
    for name, record in registry["profiles"].items():
        match(name, LABEL, "profile name")
        object_fields(record, ("baseline", "risk_checks", "require_model"), name)
        baseline = frozenset(labels(record["baseline"], CHECK_ID, f"{name} baseline"))
        object_fields(record["risk_checks"], RISK, f"{name} risk policy")
        tiers = tuple(
            frozenset(labels(record["risk_checks"][risk], CHECK_ID, f"{name} {risk}", allow_empty=True))
            for risk in RISK
        )
        require(baseline | set().union(*tiers) <= checks.keys(), f"{name} references unknown check")
        require(type(record["require_model"]) is bool, f"{name} require_model must be boolean")
        require(
            not record["require_model"] or "formal.model" in checks and "formal.model" in baseline,
            f"{name} requires a registered formal model check",
        )
        profiles[name] = baseline, tiers, record["require_model"]
    return checks, profiles


def _markdown_rows(data, pattern, where):
    document = data.decode("utf-8")
    rows = []
    fence = None
    for line in document.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if marker:
            token, suffix = marker.groups()
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
            continue
        if fence is not None or not line.startswith("|"):
            continue
        columns = [part.strip() for part in line.removeprefix("|").removesuffix("|").split("|")]
        if columns and re.fullmatch(pattern, columns[0]):
            rows.append(columns)
    return index(sequence(rows, where), lambda columns: columns[0].split()[0], where)


def _check_links(values, checks, required, where):
    links = labels(values, CHECK_ID, where)
    require(links <= checks.keys(), f"{where} references undeclared check")
    require(links <= required, f"{where} uses a check marked optional")
    return sorted(links)


def packet_digests(feature_dir):
    """Hash a packet under development, omitting artifacts that have yet to be created."""
    folder = Path(feature_dir)
    require(not folder.is_symlink() and folder.is_dir(), "expected actual feature directory")
    values = {}
    for name, filename in (PACKET_FILES | {"model": "model.qnt"}).items():
        path = folder / filename
        if name == "spec" or path.exists() or path.is_symlink():
            values[name] = digest(read_file(path))
    if "plan" in values:
        values["design"] = values["plan"]
    return values


def load_contract(feature_dir, registry_path):
    """Resolve checks from protected registry and bind each trace edge to tracked input bytes."""
    folder = Path(feature_dir)
    require(not folder.is_symlink() and folder.is_dir(), "expected actual feature directory")
    data = {name: read_file(folder / filename) for name, filename in PACKET_FILES.items()}
    registry_data = read_file(registry_path)
    registry, profiles = _registry(registry_data)
    contract = object_fields(
        parse_contract(data["contract"]),
        ("schema_version", "feature", "spec_revision", "risk", "profile", "requirements", "invariants", "checks"),
        "contract",
    )
    version(contract["schema_version"], "contract schema")
    feature = match(contract["feature"], FEATURE, "feature ID")
    require(contract["spec_revision"] == digest(data["spec"]), "spec revision does not match spec.md")
    risk = contract["risk"]
    require(risk in RISK, "invalid risk")
    profile = match(contract["profile"], LABEL, "profile")
    require(profile in profiles, "unknown profile")
    baseline, tiers, require_model = profiles[profile]
    data["design"] = data["plan"]
    model = folder / "model.qnt"
    if require_model or model.exists() or model.is_symlink():
        data["model"] = read_file(model)
        require("formal.model" in registry, "formal model check is unregistered")
    if risk == "high":
        plan_words = data["plan"].decode("utf-8").casefold()
        require(
            re.search(r"\broll(?:out|s? out)\b", plan_words) or re.search(r"\bbootstrap\b", plan_words),
            "high-risk plan requires rollout instructions",
        )
        require(re.search(r"\broll(?:back|s? back)\b", plan_words), "high-risk plan requires rollback instructions")

    declared = {}
    for record in sequence(contract["checks"], "checks"):
        object_fields(record, ("id", "oracle", "required"), "check")
        identifier = match(record["id"], CHECK_ID, "check ID")
        require(identifier not in declared, f"duplicate check: {identifier}")
        require(identifier in registry, f"unregistered check: {identifier}")
        require(record["oracle"] == registry[identifier].oracle, f"unregistered oracle for {identifier}")
        require(type(record["required"]) is bool, f"{identifier} required must be boolean")
        declared[identifier] = record["required"]
    required = frozenset(check for check, mandatory in declared.items() if mandatory)
    risk_required = frozenset().union(*tiers[:RISK.index(risk) + 1])
    require(baseline | risk_required <= required, "contract omits or downgrades a protected required check")
    require("model" not in data or "formal.model" in required, "formal model has no required check")

    acceptance = _markdown_rows(data["spec"], r"AC-[0-9]{3}", "spec acceptance IDs")
    for identifier, columns in acceptance.items():
        require(len(columns) >= 2 and columns[1], f"missing acceptance description: {identifier}")
    task_rows = _markdown_rows(data["tasks"], r"T[0-9]{2,}(?: \[P\])?", "task IDs")
    design = _markdown_rows(data["plan"], CHECK_ID, "design checks")
    for identifier in required:
        require(
            identifier in design and len(design[identifier]) >= 2 and design[identifier][1],
            f"missing verification design for {identifier}",
        )

    coverage = {}
    for record in sequence(contract["requirements"], "requirements"):
        object_fields(record, ("id", "tasks", "checks"), "requirement")
        identifier = match(record["id"], r"AC-[0-9]{3}", "acceptance ID")
        require(identifier not in coverage, f"duplicate acceptance ID: {identifier}")
        task_ids = sorted(labels(record["tasks"], r"T[0-9]{2,}", f"{identifier} tasks"))
        for task in task_ids:
            task_text = " ".join(task_rows.get(task, ()))
            require(identifier in re.findall(r"\bAC-[0-9]{3}\b", task_text), f"{task} does not trace {identifier}")
        coverage[identifier] = {
            "id": identifier,
            "tasks": task_ids,
            "checks": _check_links(record["checks"], declared, required, identifier),
        }
    require(coverage.keys() == acceptance.keys(), "contract acceptance IDs differ from spec acceptance IDs")

    invariants = {}
    for record in sequence(contract["invariants"], "invariants"):
        object_fields(record, ("id", "description", "checks"), "invariant")
        identifier = match(record["id"], r"INV-[0-9]{3}", "invariant ID")
        require(identifier not in invariants, f"duplicate invariant ID: {identifier}")
        invariants[identifier] = {
            "id": identifier,
            "description": text(record["description"], f"{identifier} description"),
            "checks": _check_links(record["checks"], declared, required, identifier),
        }
    trace = tuple(coverage.values()) + tuple(invariants.values())
    traced_checks = set().union(*(set(edge["checks"]) for edge in trace))
    require(required <= traced_checks, "required check lacks an acceptance or invariant trace")
    return Contract(
        feature, risk, profile, tuple(sorted((name, digest(content)) for name, content in data.items())),
        digest(registry_data), baseline, tiers, tuple(sorted(registry.items())), required, trace, require_model,
    )
