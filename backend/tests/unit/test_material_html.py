import codecs

import pytest

from rpb.adapters.material_html import extract_html_text
from rpb.adapters.material_reimport import RemovedMaterial, reimport_target
from rpb.adapters.material_text import MaterialTextError, prepare_material_text
from rpb.modules.construction.domain.material_identity import material_format_group


@pytest.mark.parametrize("format", ["html", "htm"])
def test_html_extracts_ordered_visible_text_and_stable_offsets(format):
    raw = (
        codecs.BOM_UTF8
        + (
            '<!doctype HTML><html><head><title>忽略标题</title><link href="https://example.invalid">'
            "</head><body><h1>温度 &amp; 时间</h1><p>甲<strong>乙</strong>🌞。"
            '<img src="https://example.invalid/image" alt="图示替代文字">'
            '<span hidden>隐藏文本</span><span style="display:none !important">忽略样式</span>'
            "<span style='visibility:hidden'>忽略不可见内容</span></p>"
            "<style>.hidden { color: red }</style><script>脚本内容</script>"
            '<iframe src="https://example.invalid/frame">框架说明</iframe>'
            '<form action="https://example.invalid/form"><p>表单文字</p></form>'
            "<template><div>模板文字</div></template><!--评论内容-->"
            "<table><tr><th>温度</th><th>时间</th></tr><tr><td>17</td><td>9:00</td></tr></table>"
            "<pre>保持\r\n  缩进</pre><p>&lt;字面标签&gt;。</p></body></html>"
        ).encode()
    )

    prepared = prepare_material_text(raw, format)
    assert prepared == (
        "温度 & 时间\n\n甲乙🌞。\n\n温度 时间\n\n17 9:00\n\n保持\n  缩进\n\n<字面标签>。"
    )
    assert prepared[9:13] == "甲乙🌞。"
    assert prepare_material_text(raw, format) == prepared
    assert material_format_group(format) == "html"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("<head><title>metadata</title><body><p>观测<p>下一段", "观测\n\n下一段"),
        ("<!doctype html><html><head><title>metadata</title><p>Visible body", "Visible body"),
        ("<p>前</p><p hidden>隐藏<p>后", "前\n\n后"),
        ("<ul><li hidden>Redacted<li>Visible</ul>", "Visible"),
        ("<dialog>Closed</dialog><dialog open>Visible</dialog>", "Visible"),
        ("<details><summary>显示</summary><p>隐藏</p></details>", "显示"),
        ("<details open><summary>显示</summary><p>详情</p></details>", "显示\n\n详情"),
        ("<html hidden><body><p>Hidden root</p></body></html>", ""),
        ('<html style="display:none"><body>Hidden root</body></html>', ""),
        ("<fieldset><legend>监测站</legend><ins>新数据</ins></fieldset>", "监测站\n\n新数据"),
        ("<img hidden><link hidden><p>Visible</p>", "Visible"),
        ("<p>前</p><div hidden><div>隐藏</div>仍隐藏</div><p>后</p>", "前\n\n后"),
        ("<p>前</p><script/>隐藏这个文本</script><p>后</p>", "前\n\n后"),
        ("<p>前</p><script>截断的脚本", "前"),
        ("<body><script>non-body</script><p>&nbsp;</p></body>", ""),
        ("<svg><title>SVG image</title></svg>", None),
        ("plain,renamed\r\n1,2", None),
        ('sample,notes\nA,"<p>Observation</p>"\nB,"Keep unchanged"\n', None),
        ("<p>A</p>,1\n<p>B</p>,2", None),
        ("<p>a,b</p>\n<p>c,d</p>", "a,b\n\nc,d"),
        ("<p>first &lt;b&gt; and <b>inline</p>", "first <b> and inline"),
    ],
)
def test_static_html_content_boundaries(source, expected):
    assert extract_html_text(source) == expected


@pytest.mark.parametrize(
    "raw", [b"<p>\xff</p>", b"<p>\x00</p>", b"<body><p> \t</p></body>", b"<dialog>Closed</dialog>"]
)
def test_unreadable_html_has_no_text_revision(raw):
    with pytest.raises(MaterialTextError):
        prepare_material_text(raw, "html")


def test_input_is_document_text_and_nested_nodes_need_no_recursive_traversal(tmp_path):
    other = tmp_path / "other.html"
    other.write_text("<p>Not part of the submitted document</p>")
    assert extract_html_text(str(other)) is None
    assert extract_html_text("<div>" * 1300 + "Deep body" + "</div>" * 1300) == "Deep body"


def test_automatic_reimport_matches_the_format_group_and_explicit_selection_is_preserved():
    html = {"asset_id": "html-asset", "title": "观测.HTML"}
    plain = {"asset_id": "plain-asset", "title": "观测.TXT"}
    retired = {
        "html-asset": RemovedMaterial("html", html),
        "plain-asset": RemovedMaterial("plain_text", plain),
    }
    upload = {"content_format": "htm", "title": "观测"}
    assert reimport_target(upload, retired) == html
    assert reimport_target(upload, {"plain-asset": retired["plain-asset"]}) is None
    assert reimport_target(upload | {"content_format": "rst"}, retired) == plain
    assert reimport_target(upload | {"reimport_asset_id": "plain-asset"}, retired) == plain
