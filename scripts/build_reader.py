"""Validate a document workflow and embed its data in the offline reader."""

import argparse
from collections import deque
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "reader.html"
OVERVIEW_SCRIPT = TEMPLATE.with_name("overview.js")
PLACEHOLDER = "<!--READER_DATA-->"
OVERVIEW_PLACEHOLDER = "/*OVERVIEW_LOGIC*/"
NODE_KINDS = {"action", "decision", "issue", "check", "gap", "note", "plan", "result"}
EDGE_KINDS = {"next", "branch", "return", "note"}


def record(value, at, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{at}: expected an object")
    missing = set(required) - value.keys()
    unknown = value.keys() - (set(required) | set(optional))
    if missing:
        raise ValueError(f"{at}: missing fields {', '.join(sorted(missing))}")
    if unknown:
        raise ValueError(f"{at}: unknown fields {', '.join(sorted(unknown))}")
    return value


def string(value, at):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{at}: expected a nonempty string")
    return value


def list_value(value, at, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"{at}: expected {'a nonempty' if nonempty else 'an'} array")
    return value


def register(value, at, seen):
    key = string(value, at)
    if key in seen:
        raise ValueError(f"{at}: duplicate ID {key!r}")
    seen.add(key)
    return key


def optional_strings(value, at, *fields):
    for field in fields:
        if field in value:
            string(value[field], f"{at}.{field}")


def check_acyclic(node_ids, edges, at):
    adjacency = {key: [] for key in node_ids}
    indegree = dict.fromkeys(node_ids, 0)
    for start, end, kind, _ in edges:
        if kind != "return":
            adjacency[start].append(end)
            indegree[end] += 1
    ready = deque(key for key in node_ids if indegree[key] == 0)
    visited = 0
    while ready:
        key = ready.popleft()
        visited += 1
        for target in adjacency[key]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if visited != len(node_ids):
        raise ValueError(f"{at}: graph has a cycle without an explicit return edge")


def check_edges(value, at, endpoint_ids, endpoint_label):
    edges = set()
    for index, edge in enumerate(list_value(value, at)):
        here = f"{at}[{index}]"
        record(edge, here, ("from", "to"), ("kind", "label"))
        start = string(edge["from"], f"{here}.from")
        end = string(edge["to"], f"{here}.to")
        for key in (start, end):
            if key not in endpoint_ids:
                raise ValueError(f"{here}: unknown {endpoint_label} ID {key!r}")
        optional_strings(edge, here, "kind", "label")
        kind = edge.get("kind", "next")
        if kind not in EDGE_KINDS:
            raise ValueError(f"{here}.kind: expected one of {', '.join(sorted(EDGE_KINDS))}")
        if kind == "branch" and "label" not in edge:
            raise ValueError(f"{here}.label: required for branch, describe its condition or trigger")
        item = (start, end, kind, edge.get("label"))
        if item in edges:
            raise ValueError(f"{here}: duplicate edge")
        edges.add(item)
    check_acyclic(endpoint_ids, edges, at)


def check_stage(stage, at, stage_ids, source_ids):
    record(stage, at, ("id", "title", "nodes", "edges"))
    register(stage["id"], f"{at}.id", stage_ids)
    string(stage["title"], f"{at}.title")
    node_ids = set()
    for index, node in enumerate(list_value(stage["nodes"], f"{at}.nodes", nonempty=True)):
        here = f"{at}.nodes[{index}]"
        record(node, here, ("id", "label", "refs"), ("detail", "kind"))
        register(node["id"], f"{here}.id", node_ids)
        string(node["label"], f"{here}.label")
        optional_strings(node, here, "detail", "kind")
        if node.get("kind", "action") not in NODE_KINDS:
            raise ValueError(f"{here}.kind: expected one of {', '.join(sorted(NODE_KINDS))}")
        refs = set()
        for ref in list_value(node["refs"], f"{here}.refs", nonempty=True):
            ref = register(ref, f"{here}.refs", refs)
            if ref not in source_ids:
                raise ValueError(f"{here}.refs: unknown source ID {ref!r}")

    check_edges(stage["edges"], f"{at}.edges", node_ids, "stage node")


def validate(data):
    record(data, "document", ("version", "title", "sources", "stages"), ("sourceLabel", "stageLinks"))
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("document.version: expected integer 1")
    string(data["title"], "document.title")
    optional_strings(data, "document", "sourceLabel")
    source_ids = set()
    for index, source in enumerate(list_value(data["sources"], "sources", nonempty=True)):
        here = f"sources[{index}]"
        record(source, here, ("id", "locator", "text"), ("zh",))
        register(source["id"], f"{here}.id", source_ids)
        string(source["locator"], f"{here}.locator")
        string(source["text"], f"{here}.text")
        optional_strings(source, here, "zh")
    stage_ids = set()
    for index, stage in enumerate(list_value(data["stages"], "stages", nonempty=True)):
        check_stage(stage, f"stages[{index}]", stage_ids, source_ids)
    if "stageLinks" in data:
        check_edges(data["stageLinks"], "stageLinks", stage_ids, "stage")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def render(data, template):
    if template.count(PLACEHOLDER) != 1:
        raise ValueError("reader template must contain exactly one data placeholder")
    if template.count(OVERVIEW_PLACEHOLDER) != 1:
        raise ValueError("reader template must contain exactly one overview placeholder")
    overview = OVERVIEW_SCRIPT.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c")
    return template.replace(OVERVIEW_PLACEHOLDER, overview, 1).replace(PLACEHOLDER, payload, 1)


def write_page(output, content, force):
    output.parent.mkdir(parents=True, exist_ok=True)
    if not force:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        return
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=output.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="UTF-8 JSON workflow data")
    parser.add_argument("output", nargs="?", type=Path, help="output HTML file")
    parser.add_argument("--check", action="store_true", help="validate data without generating HTML")
    parser.add_argument("--force", action="store_true", help="overwrite the output file")
    args = parser.parse_args()
    if args.check and args.output:
        parser.error("--check cannot be combined with an output path")
    if not args.check and args.output is None:
        parser.error("output is required unless --check is supplied")
    try:
        data = json.loads(args.data.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        validate(data)
        if not args.check:
            if args.output.suffix.lower() != ".html":
                raise ValueError("output must have an .html extension")
            if args.output.resolve() in {args.data.resolve(), TEMPLATE.resolve()}:
                raise ValueError("output must differ from the input and template")
            write_page(args.output, render(data, TEMPLATE.read_text(encoding="utf-8")), args.force)
    except (OSError, ValueError) as error:
        print(f"build_reader: {error}", file=sys.stderr)
        return 1
    print(f"Validated {len(data['stages'])} stage(s), {len(data['sources'])} source passage(s).")
    if args.output:
        print(args.output.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
