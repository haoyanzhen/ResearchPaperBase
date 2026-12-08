import json

import pytest

from rpb.adapters.material_notebook import MAX_NOTEBOOK_STRUCTURE_TOKENS
from rpb.adapters.material_text import MaterialTextError, prepare_notebook, validate_material_upload
from rpb.modules.account_config.application.ports import AccountError


def raw_notebook(cells, **fields):
    return json.dumps(
        {"nbformat": 4, "nbformat_minor": 2, "metadata": {}, "cells": cells, **fields}
    ).encode()


def test_notebook_text_maps_cells_and_text_outputs_without_running_code(tmp_path):
    sentinel = tmp_path / "should-not-exist"
    code = f"from pathlib import Path\nPath({str(sentinel)!r}).touch()"
    raw = raw_notebook(
        [
            {"cell_type": "markdown", "metadata": {}, "source": ["观测🌞\r\n", "结论"]},
            {
                "cell_type": "code",
                "metadata": {},
                "source": code,
                "execution_count": 1,
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": ["保存值=", "42\n"]},
                    {
                        "output_type": "display_data",
                        "data": {"image/png": "IMAGE", "text/plain": "表"},
                    },
                    {
                        "output_type": "display_data",
                        "data": {"text/html": "<script>NOT_TEXT</script>"},
                    },
                    {
                        "output_type": "error",
                        "ename": "NameError",
                        "evalue": "x",
                        "traceback": ["frame"],
                    },
                ],
            },
            {"cell_type": "raw", "metadata": {}, "source": "静态附注"},
        ]
    )
    notebook = prepare_notebook(b"\xef\xbb\xbf" + raw)
    assert notebook.omitted and not sentinel.exists()
    assert "[单元格 2 · 已保存输出 1（本次未执行）]" in notebook.text
    assert "IMAGE" not in notebook.text and "NOT_TEXT" not in notebook.text
    assert [
        (
            part["cell"],
            part["kind"],
            part["output"],
            notebook.text[part["start_offset"] : part["end_offset"]],
        )
        for part in notebook.spans
    ] == [
        (1, "markdown", None, "观测🌞\r\n结论"),
        (2, "code", None, code),
        (2, "saved_output", 1, "保存值=42\n"),
        (2, "saved_output", 2, "表"),
        (2, "saved_output", 4, "NameError: x\nframe"),
        (3, "raw", None, "静态附注"),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"cells": []}',
        raw_notebook([], nbformat=3),
        raw_notebook([], nbformat="4"),
        raw_notebook([], nbformat_minor=True),
        raw_notebook([], nbformat_minor=-1),
        raw_notebook([{"cell_type": "markdown", "source": ["ok", 42], "metadata": {}}]),
        raw_notebook([{"cell_type": "markdown", "source": 0.2, "metadata": {}}]),
        raw_notebook([{"cell_type": "markdown", "source": "a\x00b", "metadata": {}}]),
        raw_notebook([{"cell_type": "markdown", "source": "a\ud800b", "metadata": {}}]),
        raw_notebook([{"cell_type": "code", "source": "x", "outputs": {}, "metadata": {}}]),
        raw_notebook(
            [
                {
                    "cell_type": "code",
                    "source": "x",
                    "metadata": {},
                    "outputs": [{"output_type": "display_data", "data": {"text/plain": 1.25}}],
                }
            ]
        ),
        raw_notebook(
            [
                {
                    "cell_type": "code",
                    "source": "x",
                    "outputs": [{"output_type": "stream", "name": "stdout", "text": 1}],
                    "metadata": {},
                }
            ]
        ),
    ],
)
def test_bad_notebook_has_no_prepared_text(raw):
    with pytest.raises(MaterialTextError, match="invalid notebook structure"):
        prepare_notebook(raw)


def test_non_text_only_output_does_not_create_body():
    raw = raw_notebook(
        [
            {
                "cell_type": "code",
                "metadata": {},
                "source": " ",
                "outputs": [
                    {"output_type": "display_data", "data": {"image/png": "IMAGE"}},
                ],
            }
        ]
    )
    validate_material_upload("material", "image.ipynb", raw)
    with pytest.raises(MaterialTextError, match="empty text content"):
        prepare_notebook(raw)


def test_ignored_attachments_do_not_change_body_or_spans():
    cell = {"cell_type": "markdown", "metadata": {}, "source": "正文"}
    source_only = prepare_notebook(raw_notebook([cell]))
    with_attachment = prepare_notebook(
        raw_notebook([{**cell, "attachments": {"cover.png": {"image/png": "image"}}}])
    )
    assert with_attachment.omitted and not source_only.omitted
    assert with_attachment.text == source_only.text
    assert with_attachment.spans == source_only.spans


def test_v4_notebook_preserves_named_streams_and_ignores_large_metadata_numbers():
    raw = raw_notebook(
        [
            {
                "id": "progress",
                "cell_type": "code",
                "metadata": {},
                "source": "pass",
                "execution_count": None,
                "outputs": [{"output_type": "stream", "name": "progress", "text": "保存的进度"}],
            }
        ],
        nbformat_minor=5,
        metadata={"opaque_number": "long-integer"},
    ).replace(b'"long-integer"', b"9" * 5000)
    notebook = prepare_notebook(raw)
    assert "保存的进度" in notebook.text
    assert notebook.spans[-1]["kind"] == "saved_output"
    assert "9" * 5000 not in notebook.text


@pytest.mark.parametrize(("name", "value"), [("", " "), ("\x1b", "\u200b")])
def test_empty_error_output_does_not_supply_body(name, value):
    raw = raw_notebook(
        [
            {
                "cell_type": "code",
                "source": " ",
                "metadata": {},
                "outputs": [
                    {"output_type": "error", "ename": name, "evalue": value, "traceback": []}
                ],
            }
        ]
    )
    validate_material_upload("material", "empty.ipynb", raw)
    with pytest.raises(MaterialTextError, match="empty text content"):
        prepare_notebook(raw)


def test_notebook_budget_bounds_decoded_structure_but_not_punctuation_in_source():
    punctuation = "[]{}:," * MAX_NOTEBOOK_STRUCTURE_TOKENS
    raw = raw_notebook([{"cell_type": "raw", "metadata": {}, "source": punctuation}])
    assert prepare_notebook(raw).text.endswith(punctuation)
    raw = raw_notebook([], metadata={"opaque": [0] * MAX_NOTEBOOK_STRUCTURE_TOKENS})
    with pytest.raises(AccountError) as exc:
        validate_material_upload("material", "budget.ipynb", raw)
    assert (exc.value.status, exc.value.code) == (422, "VALIDATION_FILE_UNREADABLE")
