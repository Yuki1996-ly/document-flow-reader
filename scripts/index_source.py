"""Index exact source passages for an offline document workflow."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile


LINE_BREAK = re.compile(r"(\r\n|\r|\n)")
TIMESTAMP = r"(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9][.,][0-9]{3}"
CUE_TIMING = re.compile(
    rf"[ \t]*(?P<start>{TIMESTAMP})[ \t]+-->[ \t]+(?P<end>{TIMESTAMP})(?:[ \t]+.*)?"
)


def physical_lines(text):
    parts = LINE_BREAK.split(text)
    return list(zip(parts[::2], [*parts[1::2], ""]))


def paragraph_spans(lines):
    """Yield half-open ranges of nonblank physical lines."""
    start = None
    for number, (content, _) in enumerate(lines):
        if content.strip():
            if start is None:
                start = number
        elif start is not None:
            yield start, number
            start = None
    if start is not None:
        yield start, len(lines)


def line_locator(start, stop):
    if stop == start + 1:
        return f"第 {stop} 行"
    return f"第 {start + 1}–{stop} 行"


def literal_span(lines, start, stop):
    return "".join(content + ending for content, ending in lines[start:stop - 1]) + lines[stop - 1][0]


def subtitle_passages(lines):
    is_vtt = bool(re.fullmatch(r"WEBVTT(?:[ \t]+.*)?", lines[0][0]))
    for start, stop in paragraph_spans(lines):
        first = lines[start][0]
        if is_vtt and start == 0:
            if any("-->" in content for content, _ in lines[start:stop]):
                raise ValueError("WebVTT header must be followed by a blank line before the first cue")
            continue
        if is_vtt and (re.match(r"NOTE(?:[ \t]|$)", first) or first in {"STYLE", "REGION"}):
            continue
        timing_line = start
        match = CUE_TIMING.fullmatch(first)
        if match is None and stop > start + 1:
            timing_line += 1
            match = CUE_TIMING.fullmatch(lines[timing_line][0])
        if match is None or timing_line + 1 >= stop:
            raise ValueError(
                f"{line_locator(start, stop)}: expected an SRT/WebVTT cue with a time range and text; "
                "use --mode paragraph for other transcript formats"
            )
        location = f"{match['start']} → {match['end']}（{line_locator(timing_line + 1, stop)}）"
        yield {"locator": location, "text": literal_span(lines, timing_line + 1, stop)}


def source_passages(lines, mode, zh_line):
    if mode == "subtitle":
        yield from subtitle_passages(lines)
        return
    if mode == "line":
        for index, (content, _) in enumerate(lines, 1):
            if content.strip():
                yield {"locator": line_locator(index - 1, index), "text": content}
        return
    for start, stop in paragraph_spans(lines):
        locator = line_locator(start, stop)
        if mode == "bilingual-pairs":
            if stop != start + 2:
                raise ValueError(
                    f"{locator}: expected two nonblank lines in each bilingual block; "
                    "use --mode paragraph for other bilingual layouts"
                )
            first, second = lines[start][0], lines[start + 1][0]
            zh, other = (first, second) if zh_line == "first" else (second, first)
            yield {"locator": locator, "text": other, "zh": zh}
        else:
            yield {"locator": locator, "text": literal_span(lines, start, stop)}


def write_index(output, content, force):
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
    parser.add_argument("source", type=Path, help="PDF, UTF-8 text, transcript, SRT or WebVTT file")
    parser.add_argument("output", type=Path, help="output JSON source index")
    parser.add_argument(
        "--mode", choices=("paragraph", "line", "bilingual-pairs", "subtitle"),
        help="how to split text (default: paragraph); PDF uses physical pages"
    )
    parser.add_argument(
        "--zh-line", choices=("first", "second"),
        help="Chinese line within each explicit bilingual pair (default: second)"
    )
    parser.add_argument("--force", action="store_true", help="overwrite an existing output index")
    parser.add_argument("--source-id", help="give this file a unique namespace, for example talk or slides")
    args = parser.parse_args()
    if args.zh_line and args.mode != "bilingual-pairs":
        parser.error("--zh-line requires --mode bilingual-pairs")
    try:
        if args.output.suffix.lower() != ".json":
            raise ValueError("output must have a .json extension")
        if args.output.resolve() == args.source.resolve():
            raise ValueError("output must differ from the original source")
        is_pdf = args.source.suffix.lower() == ".pdf"
        namespace = args.source_id if args.source_id is not None else ("pdf" if is_pdf else None)
        if namespace is not None and (not namespace.strip() or ":" in namespace or namespace != namespace.strip()):
            raise ValueError("--source-id must be nonblank without colons or surrounding spaces")
        content = args.source.read_bytes()
        if is_pdf:
            if args.mode:
                raise ValueError("--mode applies only to text inputs; PDF pages are indexed automatically")
            from pdf_source import pdf_passages
            excerpts = pdf_passages(content)
        else:
            lines = physical_lines(content.decode("utf-8-sig"))
            excerpts = source_passages(lines, args.mode or "paragraph", args.zh_line)
        passages = []
        for number, passage in enumerate(excerpts, 1):
            key = f"{'p' if is_pdf else 's'}{number:05d}"
            if namespace is not None:
                key = f"{namespace}:{key}"
                passage.update(sourceId=namespace, sourceName=args.source.name)
            if "zh" in passage:
                passage["translationOrigin"] = "source"
            passages.append({"id": key, **passage})
        if not passages:
            raise ValueError("no nonblank source passages found")
        index = {"version": 1, "sourceLabel": args.source.name, "sources": passages}
        if namespace is not None:
            index.update(sourceId=namespace, sha256=sha256(content).hexdigest())
        write_index(args.output, json.dumps(index, ensure_ascii=False, indent=2) + "\n", args.force)
    except (OSError, ValueError) as error:
        print(f"index_source: {error}", file=sys.stderr)
        return 1
    print(f"Indexed {len(passages)} source passage(s).")
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
