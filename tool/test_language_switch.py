"""Browser checks for bilingual reading. Requires Python Playwright.

python tool/test_language_switch.py --browser-path /path/to/chrome
"""

import argparse
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

from generate_language_data import PREFIX


ROOT = Path(__file__).resolve().parents[1]


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = unquote(urlsplit(path).path)
        if path.startswith("/book/"):
            path = path[len("/book/"):]
        return str(ROOT / "site" / path.lstrip("/"))

    def log_message(self, *args):
        pass

    def copyfile(self, source, output):
        try:
            super().copyfile(source, output)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # A navigation may cancel an image request from the previous page.
            pass


EXPECTED_TEXT = """data => {
  const doc = new DOMParser().parseFromString(data.body, 'text/html');
  return {title: data.title,
    text: doc.body.textContent.replace(/\\s+/g, ' ').trim(),
    labels: Array.from(doc.body.querySelectorAll('[title], [alt]')).map(el =>
      [el.tagName, el.getAttribute('title'), el.getAttribute('alt')])};
}"""

PAGE_TEXT = """() => {
  const body = document.body.cloneNode(true);
  body.querySelector('#book-language-toggle').remove();
  body.querySelectorAll('pre, code, script, style, kbd, samp').forEach(el => el.textContent = '');
  return {title: document.title,
    text: body.textContent.replace(/\\s+/g, ' ').trim(),
    labels: Array.from(body.querySelectorAll('[title], [alt]')).map(el =>
      [el.tagName, el.getAttribute('title'), el.getAttribute('alt')])};
}"""

PROTECTED_CONTENT = """() => ({
  code: Array.from(document.querySelectorAll('pre, code, script, style')).map(el => el.innerHTML),
  elements: Array.from(document.querySelectorAll('body [id], body [name], body [src]')).map(el =>
    [el.tagName, el.id, el.getAttribute('name'), el.getAttribute('src')])
})"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-path")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/book/"
    errors = []

    try:
        with sync_playwright() as playwright:
            options = {"headless": True}
            if args.browser_path:
                options["executable_path"] = args.browser_path
            browser = playwright.chromium.launch(**options)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            # All assets are local. Do not depend on analytics or remote fonts.
            context.route("**/*", lambda route: route.continue_()
                          if urlsplit(route.request.url).hostname == "127.0.0.1"
                          else route.abort())
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text)
                    if "Could not initialize the language switch" in message.text else None)

            pages = sorted((ROOT / "site").glob("*.html"))
            for path in pages:
                page.goto(base + path.name + "?lang=zh", wait_until="load")
                button = page.locator("#book-language-toggle")
                button.wait_for()
                source = (ROOT / "site" / "language-data" / (path.stem + ".js")).read_text(encoding="utf-8")
                versions = json.loads(source[len(PREFIX):].rstrip().removesuffix(";"))
                chinese = page.evaluate(EXPECTED_TEXT, versions["zh"])
                english = page.evaluate(EXPECTED_TEXT, versions["en"])
                assert page.evaluate(PAGE_TEXT) == chinese, (path.name, "initial Chinese")
                before = page.evaluate(PROTECTED_CONTENT)
                button.click()
                assert page.evaluate(PAGE_TEXT) == english, (path.name, "English content")
                assert page.evaluate(PROTECTED_CONTENT) == before, (path.name, "code or anchors changed")
                assert page.locator("html").get_attribute("lang") == "en"
                button.click()
                assert page.evaluate(PAGE_TEXT) == chinese, (path.name, "Chinese restored")
                assert page.evaluate(PROTECTED_CONTENT) == before, (path.name, "code or anchors changed")
                assert page.locator("html").get_attribute("lang") == "zh-CN"

            print(f"PASS: exact English and Chinese text, labels, and unchanged code on {len(pages)} pages.", flush=True)

            page.goto(base + "scanning.html?lang=zh#recognizing-lexemes", wait_until="load")
            button = page.locator("#book-language-toggle")
            button.click()
            assert urlsplit(page.url).fragment == "recognizing-lexemes"
            page.reload(wait_until="load")
            assert button.inner_text() == "中文"
            page.goto(base + "contents.html", wait_until="load")
            assert page.locator("html").get_attribute("lang") == "en"
            page.locator('article a[href*="introduction.html"]').first.click()
            page.wait_for_load_state("load")
            assert page.locator("html").get_attribute("lang") == "en"

            button = page.locator("#book-language-toggle")
            button.focus()
            page.keyboard.press("Space")
            assert page.locator("html").get_attribute("lang") == "zh-CN"
            page.keyboard.press("Enter")
            assert page.locator("html").get_attribute("lang") == "en"
            print("PASS: reload, chapter navigation, fragments, and keyboard switching.", flush=True)

            for viewport in [{"width": 1440, "height": 900}, {"width": 390, "height": 844}]:
                page.set_viewport_size(viewport)
                page.goto(base + "scanning.html?lang=zh", wait_until="load")
                block = page.locator("article > p").nth(20)
                block.evaluate("el => window.scrollTo(0, window.scrollY + el.getBoundingClientRect().top - 96)")
                fraction = block.evaluate("el => (96 - el.getBoundingClientRect().top) / el.getBoundingClientRect().height")
                button = page.locator("#book-language-toggle")
                button.click()
                after = block.evaluate("el => (96 - el.getBoundingClientRect().top) / el.getBoundingClientRect().height")
                assert abs(after - fraction) < 0.02, (viewport, "reading position", fraction, after)
                bounds = button.bounding_box()
                assert bounds["x"] >= 0 and bounds["y"] >= 0
                assert bounds["x"] + bounds["width"] <= viewport["width"]
                assert bounds["y"] + bounds["height"] <= viewport["height"]
                assert bounds["height"] >= 44
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), viewport
            print("PASS: desktop and mobile placement and reading position.", flush=True)

            blocked = browser.new_context(viewport={"width": 1440, "height": 900})
            blocked.route("**/*", lambda route: route.continue_()
                          if urlsplit(route.request.url).hostname == "127.0.0.1" else route.abort())
            blocked.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw new Error('blocked');}});")
            fallback = blocked.new_page()
            fallback.goto(base + "scanning.html?lang=zh", wait_until="load")
            fallback.locator("#book-language-toggle").click()
            fallback.locator('nav.wide .prev-next a.right').click()
            fallback.wait_for_load_state("load")
            assert fallback.locator("html").get_attribute("lang") == "en"
            print("PASS: language navigation when browser storage is blocked.", flush=True)

            local = browser.new_context()
            local.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith("file:") else route.abort())
            local_page = local.new_page()
            local_page.goto((ROOT / "site" / "contents.html").as_uri(), wait_until="load")
            local_page.locator("#book-language-toggle").click()
            assert local_page.locator("html").get_attribute("lang") == "en"
            local_page.locator("#book-language-toggle").click()
            assert local_page.locator("html").get_attribute("lang") == "zh-CN"
            print("PASS: switching when HTML is opened directly from disk.", flush=True)
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
