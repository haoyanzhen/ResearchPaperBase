import pytest
from playwright.sync_api import expect
from test_browser_business import browser_app, login_ui, register_ui  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one


def test_browser_txt_rename_conflict(browser_app):  # noqa: F811
    browser, base, engine, _ = browser_app
    page = browser.new_page()
    register_ui(page, base)
    login_ui(page)
    page.get_by_label("项目名称", exact=True).fill("TXT 项目")
    page.get_by_role("button", name="创建 Project", exact=True).click()
    panel = page.get_by_role("region", name="文本补充资料")

    def upload(title, body):
        panel.get_by_label("文件", exact=True).set_input_files(
            {"name": "data.txt", "mimeType": "text/plain", "buffer": body}
        )
        panel.get_by_label("上传标题").fill(title)
        panel.get_by_role("button", name="上传资料").click()
        expect(panel.get_by_role("status")).to_contain_text("资料已上传")
        assert prepare_one(engine)
        panel.get_by_role("button", name=title, exact=True).click()
        panel.get_by_role("button", name="确认资料", exact=True).click()

    upload("报告", b"first")
    expect(panel.get_by_role("status")).to_have_text("资料已确认。")
    upload("报告.txt", b"second")
    expect(panel.get_by_role("status")).to_contain_text("请修改标题后重新确认")
    panel.get_by_label("资料标题").fill("补充报告")
    panel.get_by_role("button", name="保存标题").click()
    expect(panel.get_by_role("status")).to_contain_text("标题已保存")
    panel.get_by_role("button", name="确认资料", exact=True).click()
    expect(panel.get_by_role("status")).to_have_text("资料已确认。")
    page.reload()
    expect(panel.get_by_role("button", name="补充报告", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="报告", exact=True)).to_be_visible()
    page.close()


@pytest.mark.parametrize("suffix", ["txt", "md", "rst", "html", "htm"])
def test_browser_material_run_no_readable_text(browser_app, suffix):  # noqa: F811
    from rpb.adapters.auth import AccountStore
    from rpb.adapters.run_worker import RunWorker
    from rpb.adapters.runs import RunStore
    from rpb.adapters.search_terms import TermStore

    browser, base, engine, _ = browser_app
    page = browser.new_page()
    register_ui(page, base)
    login_ui(page)
    page.get_by_label("项目名称", exact=True).fill("资料构建")
    page.get_by_role("button", name="创建 Project", exact=True).click()
    panel = page.get_by_role("region", name="文本补充资料")
    html = suffix in {"html", "htm"}
    body = b"<html><head><title>Not body</title></head><body><p>&nbsp;</p></body></html>"
    panel.get_by_label("文件", exact=True).set_input_files(
        {
            "name": f"empty.{suffix}",
            "mimeType": "text/html" if html else "text/plain",
            "buffer": body if html else b"   ",
        }
    )
    panel.get_by_label("上传标题").fill("空正文")
    panel.get_by_role("button", name="上传资料").click()
    expect(panel.get_by_role("status")).to_contain_text("资料已上传")
    assert prepare_one(engine)
    panel.get_by_role("button", name="空正文", exact=True).click()
    panel.get_by_role("button", name="确认资料", exact=True).click()
    expect(panel.get_by_role("status")).to_have_text("资料已确认。")
    run = page.get_by_role("region", name="构建运行")
    run.get_by_role("button", name="加载可选资料").click()
    run.get_by_label("空正文", exact=True).check()
    run.get_by_role("button", name="启动资料构建").click()
    expect(run.get_by_role("heading", name="排队中")).to_be_visible()
    assert RunWorker(RunStore(TermStore(AccountStore(engine))), object()).run_once()
    run.get_by_role("button", name="刷新运行与配置").click()
    expect(run.get_by_text("空正文 · 准备失败", exact=False)).to_be_visible()
    run.get_by_role("button", name="确认处理结果").click()
    expect(run.get_by_role("heading", name="失败", exact=True)).to_be_visible()
    page.close()
