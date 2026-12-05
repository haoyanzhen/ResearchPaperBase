import codecs
from uuid import uuid4

import pytest

from rpb.adapters.immutable_files import FileIntegrityError, ImmutableFileStore
from rpb.adapters.material_text import MaterialTextError, read_material_txt


def test_read_pinned_txt_preserves_offsets_and_original_download(tmp_path):
    store = ImmutableFileStore(tmp_path)
    project, attempt, doc = uuid4(), uuid4(), uuid4()
    source = "观测🌞\r\n\r\n第二段\t见\u2060 https://example.invalid/。"
    raw = codecs.BOM_UTF8 + source.encode()
    digest = store.write(project, attempt, doc, raw)
    text = read_material_txt(store, project, attempt, doc, digest)
    assert text == source
    assert text[7:10] == "第二段"
    assert store.read(project, attempt, doc, digest) == raw
    with pytest.raises(FileNotFoundError):
        read_material_txt(store, uuid4(), attempt, doc, digest)
    with pytest.raises(FileIntegrityError):
        read_material_txt(store, project, attempt, doc, "0" * 64)


@pytest.mark.parametrize(
    "raw", [b"", codecs.BOM_UTF8, b" \t\r\n", b"\xff", b"ok\x00bad", "\u200b\u2060\ufeff".encode()]
)
def test_unusable_material_has_no_prepared_text(tmp_path, raw):
    store = ImmutableFileStore(tmp_path)
    scope = uuid4(), uuid4(), uuid4()
    digest = store.write(*scope, raw)
    with pytest.raises(MaterialTextError):
        read_material_txt(store, *scope, digest)
