"""Validate a document workflow and embed its data in the offline reader."""

import argparse
from base64 import b64decode
from binascii import Error as Base64Error
from collections import deque
from hashlib import sha256
import json
from pathlib import Path
import re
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


def check_acyclic(node_ids, edges, at, cycle_message="graph has a cycle without an explicit return edge"):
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
        raise ValueError(f"{at}: {cycle_message}")


def check_refs(value, at, source_ids):
    refs = set()
    for item in list_value(value, at, nonempty=True):
        ref = register(item, at, refs)
        if ref not in source_ids:
            raise ValueError(f"{at}: unknown source ID {ref!r}")
    return refs


def check_edges(value, at, endpoint_ids, endpoint_label, source_ids):
    edges = set()
    used_sources = set()
    for index, edge in enumerate(list_value(value, at)):
        here = f"{at}[{index}]"
        record(edge, here, ("from", "to"), ("kind", "label", "refs"))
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
        if "refs" in edge:
            used_sources.update(check_refs(edge["refs"], f"{here}.refs", source_ids))
        item = (start, end, kind, edge.get("label"))
        if item in edges:
            raise ValueError(f"{here}: duplicate edge")
        edges.add(item)
    check_acyclic(endpoint_ids, edges, at)
    return used_sources


def check_stage(stage, at, stage_ids, source_ids):
    record(stage, at, ("id", "title", "nodes", "edges"))
    register(stage["id"], f"{at}.id", stage_ids)
    string(stage["title"], f"{at}.title")
    node_ids = set()
    used_sources = set()
    grouping = []
    for index, node in enumerate(list_value(stage["nodes"], f"{at}.nodes", nonempty=True)):
        here = f"{at}.nodes[{index}]"
        record(node, here, ("id", "label", "refs"), ("detail", "kind", "parent", "questions"))
        register(node["id"], f"{here}.id", node_ids)
        string(node["label"], f"{here}.label")
        optional_strings(node, here, "detail", "kind", "parent")
        if node.get("kind", "action") not in NODE_KINDS:
            raise ValueError(f"{here}.kind: expected one of {', '.join(sorted(NODE_KINDS))}")
        used_sources.update(check_refs(node["refs"], f"{here}.refs", source_ids))
        if "parent" in node:
            grouping.append((node["parent"], node["id"], "next", None))
        for q, question in enumerate(list_value(node.get("questions", []), f"{here}.questions")):
            where = f"{here}.questions[{q}]"
            record(question, where, ("text", "refs"), ("answer",))
            string(question["text"], f"{where}.text")
            optional_strings(question, where, "answer")
            used_sources.update(check_refs(question["refs"], f"{where}.refs", source_ids))

    if grouping:
        for parent, child, _, _ in grouping:
            if parent not in node_ids:
                raise ValueError(f"{at}: unknown parent {parent!r} of node {child!r}")
        check_acyclic(node_ids, grouping, at, "parent groups contain a cycle")
    used_sources.update(check_edges(stage["edges"], f"{at}.edges", node_ids, "stage node", source_ids))
    return used_sources


def check_version(data, at):
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError(f"{at}.version: expected integer 1")


def check_document_header(data, indexed=False):
    required = ("version", "title", "stages")
    optional = ("sourceLabel", "stageLinks")
    if indexed:
        record(data, "document", required, (*optional, "sourceTranslations", "sourceFingerprints"))
    else:
        record(data, "document", (*required, "sources"), optional)
    check_version(data, "document")
    string(data["title"], "document.title")
    optional_strings(data, "document", "sourceLabel")


def check_jpeg(value, at):
    prefix = "data:image/jpeg;base64,"
    if not isinstance(value, str) or not value.startswith(prefix):
        raise ValueError(f"{at}: expected an embedded JPEG data URI")
    try:
        image = b64decode(value[len(prefix):], validate=True)
    except (ValueError, Base64Error) as error:
        raise ValueError(f"{at}: invalid JPEG base64") from error
    if not image.startswith(b"\xff\xd8\xff") or not image.endswith(b"\xff\xd9"):
        raise ValueError(f"{at}: invalid JPEG data")


def check_sources(value, at):
    source_ids = set()
    for index, source in enumerate(list_value(value, at, nonempty=True)):
        here = f"{at}[{index}]"
        record(source, here, ("id", "locator", "text"),
               ("zh", "sourceId", "sourceName", "page", "media", "translationOrigin"))
        register(source["id"], f"{here}.id", source_ids)
        string(source["locator"], f"{here}.locator")
        string(source["text"], f"{here}.text")
        optional_strings(source, here, "zh", "sourceId", "sourceName")
        if "page" in source and (type(source["page"]) is not int or source["page"] < 1):
            raise ValueError(f"{here}.page: expected a positive PDF page number")
        if "translationOrigin" in source and (
            "zh" not in source or source["translationOrigin"] not in ("source", "generated")
        ):
            raise ValueError(f"{here}.translationOrigin: requires zh and 'source' or 'generated'")
        if "media" in source:
            check_jpeg(source["media"], f"{here}.media")
    return source_ids


def check_stages(data, source_ids):
    stage_ids = set()
    used_sources = set()
    for index, stage in enumerate(list_value(data["stages"], "stages", nonempty=True)):
        used_sources.update(check_stage(stage, f"stages[{index}]", stage_ids, source_ids))
    if "stageLinks" in data:
        used_sources.update(check_edges(data["stageLinks"], "stageLinks", stage_ids, "stage", source_ids))
    return used_sources


def validate(data):
    check_document_header(data)
    check_stages(data, check_sources(data["sources"], "sources"))


def apply_source_index(data, index, *, pdf_images=(), render_images=True):
    """Resolve cited IDs to source excerpts without retyping or modifying them."""
    check_document_header(data, indexed=True)
    indexes = index if isinstance(index, list) else [index]
    by_id = {}
    names = []
    fingerprints = {}
    for part in indexes:
        record(part, "source index", ("version", "sourceLabel", "sources"), ("sourceId", "sha256"))
        check_version(part, "source index")
        names.append(string(part["sourceLabel"], "source index.sourceLabel"))
        check_sources(part["sources"], "source index.sources")
        namespace = part.get("sourceId")
        if "sourceId" in part or "sha256" in part:
            string(namespace, "source index.sourceId")
            if namespace in fingerprints:
                raise ValueError(f"duplicate source namespace {namespace!r}")
            digest = string(part.get("sha256"), "source index.sha256")
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("source index.sha256: expected a lowercase SHA-256 hex digest")
            fingerprints[namespace] = digest
        for source in part["sources"]:
            key = source["id"]
            if namespace is not None and (source.get("sourceId") != namespace or not key.startswith(namespace + ":")):
                raise ValueError(f"source {key!r} does not belong to namespace {namespace!r}")
            if key in by_id:
                raise ValueError(f"duplicate source ID {key!r} across indexes; use different --source-id values")
            by_id[key] = source
    expected = data.get("sourceFingerprints", {})
    if not isinstance(expected, dict):
        raise ValueError("document.sourceFingerprints: expected an object")
    for namespace, digest in expected.items():
        if namespace not in fingerprints or fingerprints[namespace] != digest:
            raise ValueError(f"document.sourceFingerprints: wrong or missing index for {namespace!r}")

    used_sources = check_stages(data, by_id)

    translations = data.get("sourceTranslations", {})
    if not isinstance(translations, dict):
        raise ValueError("document.sourceTranslations: expected an object")
    selected = {key: dict(source) for key, source in by_id.items() if key in used_sources}
    for source_id, translation in translations.items():
        location = f"document.sourceTranslations[{source_id!r}]"
        if source_id not in selected:
            raise ValueError(f"{location}: expected a cited source ID")
        if "zh" in selected[source_id]:
            raise ValueError(f"{location}: the index already contains Chinese source text")
        selected[source_id]["zh"] = string(translation, location)
        selected[source_id]["translationOrigin"] = "generated"

    requested = set()
    for namespace, path in pdf_images:
        if namespace not in fingerprints or namespace in requested:
            raise ValueError(f"--pdf-images: unknown or duplicate source namespace {namespace!r}")
        requested.add(namespace)
        content = Path(path).read_bytes()
        if sha256(content).hexdigest() != fingerprints[namespace]:
            raise ValueError(f"--pdf-images {namespace}: PDF does not match the indexed file")
        pages = [source for source in by_id.values() if source.get("sourceId") == namespace]
        numbers = {source.get("page") for source in pages}
        if None in numbers or len(numbers) != len(pages):
            raise ValueError(f"--pdf-images {namespace}: expected one indexed passage per PDF page")
        from pdf_source import open_pdf, page_image
        with open_pdf(content) as document:
            if any(number > len(document) for number in numbers):
                raise ValueError(f"--pdf-images {namespace}: indexed page is outside the PDF")
            if render_images:
                for source in pages:
                    if source["id"] in selected:
                        selected[source["id"]]["media"] = page_image(document, source["page"])

    result = {key: value for key, value in data.items() if key not in ("sourceTranslations", "sourceFingerprints")}
    result.setdefault("sourceLabel", " · ".join(names))
    result["sources"] = list(selected.values())
    return result


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)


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
    parser.add_argument("--source-index", type=Path, action="append", help="use a source index (repeat for multiple files)")
    parser.add_argument("--pdf-images", nargs=2, action="append", default=[], metavar=("SOURCE_ID", "PDF"),
                        help="embed cited pages from the matching original PDF (repeat for multiple PDFs)")
    parser.add_argument("--check", action="store_true", help="validate data without generating HTML")
    parser.add_argument("--force", action="store_true", help="overwrite the output file")
    args = parser.parse_args()
    if args.check and args.output:
        parser.error("--check cannot be combined with an output path")
    if not args.check and args.output is None:
        parser.error("output is required unless --check is supplied")
    if args.pdf_images and not args.source_index:
        parser.error("--pdf-images requires --source-index")
    try:
        data = read_json(args.data)
        if args.source_index is None:
            validate(data)
        else:
            indexes = [read_json(path) for path in args.source_index]
            data = apply_source_index(data, indexes, pdf_images=args.pdf_images, render_images=not args.check)
        if not args.check:
            if args.output.suffix.lower() != ".html":
                raise ValueError("output must have an .html extension")
            protected = {args.data.resolve(), TEMPLATE.resolve()}
            protected.update(path.resolve() for path in args.source_index or [])
            protected.update(Path(path).resolve() for _, path in args.pdf_images)
            if args.output.resolve() in protected:
                raise ValueError("output must differ from the input, source index and template")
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
