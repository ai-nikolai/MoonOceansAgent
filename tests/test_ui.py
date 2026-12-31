"""End-to-end UI tests: the real interface in a headless browser.

The rest of the suite drives the HTTP API and the manager. These tests drive
what a user actually sees: the local server, the bundled ``app.js`` and a mock
OpenAI-compatible model, all real, in headless Chromium. They cover the default
behaviour of a fresh install — boot, start a session, send a prompt, switch
between sessions, and the sidebar notification dot.

Playwright is an optional *test* dependency, never a runtime one::

    pip install playwright && playwright install chromium

Without it this module is skipped, so ``python3 -m unittest discover -s tests``
keeps passing on a plain checkout.
"""
from __future__ import annotations

import threading
import unittest

from moonoceans.server import start_server
from test_moonoceans import MockLLM, MoonOceansBase

try:
    from playwright.sync_api import sync_playwright
    HAVE_PLAYWRIGHT = True
except ImportError:                                    # pragma: no cover
    HAVE_PLAYWRIGHT = False

TIMEOUT_MS = 30_000


class _OfflineUpdater:
    """Keep the UI off the network: /api/update answers immediately."""

    def check(self, refresh=False):
        return {"current_version": "0.0.0", "latest_version": "0.0.0",
                "update_available": False, "can_update": False,
                "frozen": False, "install_method": "source",
                "project_url": "", "error": None}

    def install_latest(self):
        return {"ok": True, "updated": False,
                "message": "Already up to date."}


@unittest.skipUnless(
    HAVE_PLAYWRIGHT,
    "playwright is not installed (pip install playwright "
    "&& playwright install chromium)")
class UiBehaviourTest(MoonOceansBase):
    """Default end-to-end behaviour of the MoonOceans web interface."""

    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls._browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls._browser.close()
        cls._playwright.stop()

    def setUp(self):
        super().setUp()
        self.page = None
        self.server = None
        self.js_errors = []

    def tearDown(self):
        if self.page is not None:
            try:
                self.page.close()
            except Exception:
                pass
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
        super().tearDown()

    # -- harness -----------------------------------------------------------

    def start_app(self, responses=None):
        """Start the server + mock model and open the interface."""
        self.llm = MockLLM(responses or [{"text": "Hello from the mock model"}])
        manager = self.local_manager()
        self.server = start_server(manager, port=0,
                                   updater=_OfflineUpdater())
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.token = self.server.token
        self.page = self._browser.new_page(
            viewport={"width": 1400, "height": 900})
        self.page.set_default_timeout(TIMEOUT_MS)
        self.page.on("pageerror", lambda exc: self.js_errors.append(str(exc)))
        self.page.on("console", self._on_console)
        self.page.goto("%s/?token=%s" % (self.base, self.token))
        self.page.wait_for_selector(".session-group")
        return self.page

    def _on_console(self, msg):
        if msg.type == "error":
            self.js_errors.append(msg.text)

    def chat_id(self):
        """The chat the interface currently has open (applySnapshot stores it)."""
        return self.page.evaluate("() => localStorage.getItem('sa.chat')")

    def new_session(self):
        """Create a session through the New session dialog.

        The composer already reads "Ready" for whichever session is open, so
        the wait has to key on the chat actually changing.
        """
        page = self.page
        previous_chat = self.chat_id()
        previous_rows = page.locator(".session-item").count()
        page.click("#new-chat-btn")
        page.wait_for_selector("#nc-workdir")
        page.fill("#nc-workdir", self.tmp)
        page.click("details.modal-section summary")   # model overrides
        page.fill("#nc-model", "mock-model")
        page.fill("#nc-url", self.llm.url)
        page.click("#nc-create")
        page.wait_for_function(
            "prev => localStorage.getItem('sa.chat') !== prev",
            arg=previous_chat)
        page.wait_for_selector("#modal-backdrop.hidden", state="attached")
        page.wait_for_selector("#composer-status:has-text('Ready')")
        page.wait_for_function(
            "n => document.querySelectorAll('.session-item').length > n",
            arg=previous_rows)
        page.wait_for_selector(".session-item.active")

    def send(self, text):
        """Send a prompt and return the assistant text it produced."""
        page = self.page
        before = page.locator("#transcript .entry-message.assistant").count()
        page.fill("#composer-input", text)
        page.click("#send-btn")
        page.wait_for_function(
            "n => document.querySelectorAll('#transcript "
            ".entry-message.assistant').length > n",
            arg=before)
        return page.locator(
            "#transcript .entry-message.assistant .message-body").last.inner_text()

    def active_session_id(self):
        return self.page.locator(
            ".session-item.active").first.get_attribute("data-session-id")

    # -- the default behaviour --------------------------------------------

    def test_boots_to_the_home_view_and_lists_the_local_host(self):
        page = self.start_app()
        page.wait_for_selector(".sessions-host-message:has-text('No sessions')")
        self.assertIn("local", page.inner_text("#sessions-list").lower())
        self.assertIn("Start a new session",
                      page.inner_text("#composer-status"))
        self.assertEqual(page.locator("#transcript .entry").count(), 0)
        self.assertEqual(self.js_errors, [])

    def test_start_a_session_and_send_a_prompt(self):
        page = self.start_app([{"text": "Hi there, I am mini-code"}])
        self.new_session()
        reply = self.send("hello")
        self.assertIn("Hi there, I am mini-code", reply)
        self.assertIn("hello",
                      page.inner_text("#transcript .entry-message.user"))
        self.assertEqual(page.locator(".session-item").count(), 1)
        self.assertEqual(self.js_errors, [])

    def test_switching_sessions_swaps_the_transcript(self):
        page = self.start_app([{"text": "reply from A"},
                               {"text": "reply from B"}])
        self.new_session()
        self.assertIn("reply from A", self.send("first"))
        first_id = self.active_session_id()
        self.new_session()
        self.assertIn("reply from B", self.send("second"))
        second_id = self.active_session_id()
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(page.locator(".session-item").count(), 2)

        row = '.session-item[data-session-id="%s"]'

        page.click(row % first_id)
        page.wait_for_selector("#transcript:has-text('reply from A')")
        self.assertNotIn("reply from B", page.inner_text("#transcript"))

        page.click(row % second_id)
        page.wait_for_selector("#transcript:has-text('reply from B')")
        self.assertNotIn("reply from A", page.inner_text("#transcript"))
        self.assertEqual(self.js_errors, [])

    def test_unread_dot_for_a_turn_finished_in_another_session(self):
        page = self.start_app([{"text": "reply from A"},
                               {"text": "reply from B"},
                               {"text": "second reply from A"}])
        self.new_session()
        self.send("first")
        first_id = self.active_session_id()
        self.new_session()
        self.send("second")
        second_id = self.active_session_id()

        dot = '.session-item[data-session-id="%s"] .session-dot'
        unread = dot % first_id + ".unread"

        # Nothing unread yet, and the session on screen never shows a dot.
        self.assertEqual(page.locator(unread).count(), 0)
        self.assertEqual(
            page.locator(dot % second_id + ".unread").count(), 0)

        # A turn finishes in A while B is the session on screen.
        chat_a = next(chat for chat in self.manager.chats.values()
                      if chat.mini_session_id == first_id)
        chat_a.send_prompt("again")
        page.wait_for_selector(unread)

        # Opening the session clears the dot again.
        page.click('.session-item[data-session-id="%s"]' % first_id)
        page.wait_for_selector("#transcript:has-text('second reply from A')")
        self.assertEqual(page.locator(unread).count(), 0)
        self.assertEqual(self.js_errors, [])

    def test_session_settings_window_opens(self):
        page = self.start_app()
        self.new_session()
        page.click("#settings-btn")
        # The rows arrive once mini-code answers /settings; the first group is
        # a closed <details>, so wait for attachment rather than visibility.
        page.wait_for_selector("#modal .setting-row", state="attached")
        self.assertIn("Session settings", page.inner_text("#modal"))
        page.click("#modal [data-modal-close]")
        page.wait_for_selector("#modal-backdrop.hidden", state="attached")
        self.assertEqual(self.js_errors, [])


if __name__ == "__main__":
    unittest.main()
