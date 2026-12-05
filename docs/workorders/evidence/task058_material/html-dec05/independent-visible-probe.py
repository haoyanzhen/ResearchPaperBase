import pytest
from playwright.sync_api import sync_playwright

from rpb.adapters.material_html import extract_html_text


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as playwright:
        with playwright.chromium.launch() as browser:
            yield browser


@pytest.mark.parametrize(('markup', 'paragraphs'), [
    ('<!doctype html><html><head><title>Document metadata</title><p>Visible body</p>', ['Visible body']),
    ('<p>Before</p><p hidden>Hidden paragraph<p>Visible paragraph', ['Before', 'Visible paragraph']),
    ('<html><body><dialog>Closed dialog text</dialog></body></html>', []),
    ('<body><details><summary>Visible summary</summary><p>Closed details</p></details></body>', ['Visible summary']),
    ('<p>Before</p><img hidden><meta hidden><link hidden><p>After</p>', ['Before', 'After']),
], ids=['implicit-head-close', 'implicit-paragraph-close', 'closed-dialog', 'closed-details', 'hidden-void'])
def test_extracts_text_visible_without_executing_or_loading_html(browser, markup, paragraphs):
    with browser.new_context(java_script_enabled=False, offline=True) as context:
        page = context.new_page()
        page.set_content(markup)
        rendered = page.locator('body').inner_text()
    assert [line.strip() for line in rendered.splitlines() if line.strip()] == paragraphs
    assert extract_html_text(markup) == '\n\n'.join(paragraphs)


@pytest.mark.parametrize('attributes', ['hidden', 'style="display:none"'])
def test_non_rendered_html_root_contributes_no_body_text(browser, attributes):
    markup = f'<html {attributes}><body><p>Hidden root text</p></body></html>'
    with browser.new_context(java_script_enabled=False, offline=True) as context:
        page = context.new_page()
        page.set_content(markup)
        assert not page.locator('p').is_visible()
    assert extract_html_text(markup) == ''
