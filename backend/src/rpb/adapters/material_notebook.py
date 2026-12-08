"""Project Jupyter Notebook cells onto inert, revision-bound material text."""

from dataclasses import dataclass
from typing import Any, TypedDict

from rpb.adapters.material_json import JsonBudgetExceeded, load_bounded_json

MAX_NOTEBOOK_STRUCTURE_TOKENS = 100_000
_CELL_LABELS = {"markdown": "Markdown", "code": "代码", "raw": "原始文本"}
_IGNORED_FLOAT = object()


class NotebookBudgetExceeded(ValueError):
    """The notebook exceeds the static parsing budget."""


@dataclass(frozen=True, slots=True)
class _IntegerLiteral:
    """Keep JSON integers inert while distinguishing them from quoted strings."""

    value: str


class NotebookSpan(TypedDict):
    cell: int
    kind: str
    output: int | None
    start_offset: int
    end_offset: int


@dataclass(frozen=True)
class NotebookText:
    text: str
    spans: list[NotebookSpan]
    omitted: bool


def _multiline(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "".join(value)
    raise ValueError("invalid notebook text field")


def _has_readable_text(value: str) -> bool:
    return any(char.isprintable() and not char.isspace() for char in value)


def _output_text(output: Any) -> tuple[str, bool]:
    if not isinstance(output, dict) or not isinstance(output.get("output_type"), str):
        raise ValueError("invalid notebook output")
    kind = output["output_type"]
    if kind == "stream":
        if not isinstance(output.get("name"), str):
            raise ValueError("invalid notebook stream")
        return _multiline(output.get("text")), False
    if kind == "error":
        name, value, trace = output.get("ename"), output.get("evalue"), output.get("traceback")
        if (
            not isinstance(name, str)
            or not isinstance(value, str)
            or not isinstance(trace, list)
            or not all(isinstance(frame, str) for frame in trace)
        ):
            raise ValueError("invalid notebook error")
        if _has_readable_text(name) and _has_readable_text(value):
            return "\n".join((f"{name}: {value}", *trace)), False
        return "\n".join((name, value, *trace)), False
    if kind in {"display_data", "execute_result"}:
        bundle = output.get("data")
        if not isinstance(bundle, dict):
            raise ValueError("invalid notebook MIME bundle")
        for mime in ("text/plain", "text/markdown"):
            if mime in bundle:
                return _multiline(bundle[mime]), len(bundle) > 1
        return "", bool(bundle)
    return "", True


def extract_notebook_text(text: str) -> NotebookText:
    try:
        notebook = load_bounded_json(
            text,
            parse_int=_IntegerLiteral,
            parse_float=lambda _: _IGNORED_FLOAT,
            max_structure_tokens=MAX_NOTEBOOK_STRUCTURE_TOKENS,
        )
    except JsonBudgetExceeded:
        raise NotebookBudgetExceeded("notebook structure exceeds parsing limits") from None
    if not isinstance(notebook, dict):
        raise ValueError("invalid notebook structure")
    major, minor = notebook.get("nbformat"), notebook.get("nbformat_minor")
    if (
        type(major) is not _IntegerLiteral
        or major.value != "4"
        or type(minor) is not _IntegerLiteral
        or (minor.value.startswith("-") and minor.value != "-0")
        or not isinstance(notebook.get("metadata"), dict)
        or not isinstance(notebook.get("cells"), list)
    ):
        raise ValueError("invalid notebook structure")

    spans: list[NotebookSpan] = []
    blocks: list[str] = []
    length = 0
    omitted = False

    def append(cell: int, kind: str, label: str, value: str, output: int | None = None) -> None:
        nonlocal length
        if "\x00" in value:
            raise ValueError("invalid notebook text character")
        value.encode("utf-8")
        if not _has_readable_text(value):
            return
        prefix = f"[单元格 {cell} · {label}]\n"
        start = length + (2 if blocks else 0) + len(prefix)
        length = start + len(value)
        blocks.append(prefix + value)
        spans.append(
            NotebookSpan(cell=cell, kind=kind, output=output, start_offset=start, end_offset=length)
        )

    for index, cell in enumerate(notebook["cells"], 1):
        if (
            not isinstance(cell, dict)
            or not isinstance(cell.get("cell_type"), str)
            or not isinstance(cell.get("metadata"), dict)
        ):
            raise ValueError("invalid notebook cell")
        kind = cell["cell_type"]
        if kind not in _CELL_LABELS:
            omitted = True
            continue
        append(index, kind, _CELL_LABELS[kind], _multiline(cell.get("source")))
        omitted = omitted or bool(cell.get("attachments"))
        if kind == "code":
            outputs = cell.get("outputs")
            if not isinstance(outputs, list):
                raise ValueError("invalid notebook outputs")
            for output_index, output in enumerate(outputs, 1):
                saved, skipped = _output_text(output)
                omitted = omitted or skipped
                append(
                    index,
                    "saved_output",
                    f"已保存输出 {output_index}（本次未执行）",
                    saved,
                    output_index,
                )

    return NotebookText("\n\n".join(blocks), spans, omitted)


def validate_notebook_structure(text: str) -> None:
    extract_notebook_text(text)
