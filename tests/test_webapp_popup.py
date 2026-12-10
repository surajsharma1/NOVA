"""A Google sign-in pop-up inside a web app opens the app's own site in the user's real browser; the embedded page is left alone."""
from core.webapps import popup_action

APP = "https://game.example.com/"


def test_google_popup_sends_the_site_to_the_browser():
    assert popup_action("https://accounts.google.com/gsi/select?client_id=1", "https://game.example.com/play", APP, False) == ("external", "https://accounts.google.com/gsi/select?client_id=1")


def test_google_popup_falls_back_to_the_app_address():
    assert popup_action("https://accounts.google.com/o/oauth2/auth", "", APP, False) == ("external", "https://accounts.google.com/o/oauth2/auth")


def test_blank_popup_is_allowed():
    assert popup_action("about:blank", "", APP, False) == ("allow", "")


def test_other_sites_open_in_the_browser_and_own_pages_stay_here():
    assert popup_action("https://other.example.org/x", APP, APP, False) == ("external", "https://other.example.org/x")
    assert popup_action("https://game.example.com/rules", APP, APP, False) == ("here", "https://game.example.com/rules")
    assert popup_action("javascript:alert(1)", APP, APP, False) == ("drop", "")


def _qt_app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _make_host(tmp_path, opened):
    from core.webapps import WebAppStore
    from core.webapps_view import WebAppHost

    class Mem:
        def __init__(self): self.d = {}
        def get(self, k): return self.d.get(k, "")
        def set(self, k, v): self.d[k] = v

    return WebAppHost(WebAppStore(Mem()), tmp_path, open_external=opened.append)


def test_signin_prompt_google_offers_popup_browser_and_copy(tmp_path):
    """Google sign-in always asks first (the old silent hand-off to a docked Chrome did nothing when no window existed)."""
    from PySide6.QtWidgets import QApplication, QPushButton
    _qt_app()
    opened = []
    host = _make_host(tmp_path, opened)
    url = "https://accounts.google.com/o/oauth2/v2/auth?client_id=123"

    host._prompt_signin("browser", url)
    dlg = host._prompts["browser"]
    buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
    assert {"Copy URL", "Open in Pop-up", "Open in Browser", "Cancel"} <= set(buttons)

    buttons["Copy URL"].click()
    assert QApplication.clipboard().text() == url
    assert buttons["Copy URL"].text() == "Copied!"

    buttons["Open in Browser"].click()
    assert opened == [url]
    assert "browser" not in host._prompts


def test_signin_prompt_non_google_offers_popup_and_browser(tmp_path):
    """Non-Google external sign-in URLs should offer 'Open in Pop-up'."""
    from PySide6.QtWidgets import QApplication, QPushButton
    _qt_app()
    opened = []
    host = _make_host(tmp_path, opened)
    url = "https://login.example.com/oauth?client_id=123"

    host._prompt_signin("browser", url)
    dlg = host._prompts["browser"]
    buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
    assert {"Copy URL", "Open in Pop-up", "Open in Browser", "Cancel"} <= set(buttons)

    buttons["Copy URL"].click()
    assert QApplication.clipboard().text() == url
    assert buttons["Copy URL"].text() == "Copied!"

    buttons["Open in Browser"].click()
    assert opened == [url]
    assert "browser" not in host._prompts


def test_signin_prompt_open_in_popup_delegates_with_kept_page(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton
    _qt_app()
    opened = []
    host = _make_host(tmp_path, opened)
    # Use a non-Google URL since Google sign-in doesn't offer 'Open in Pop-up'
    url = "https://login.example.com/oauth?client_id=1"
    popup_calls = []

    class FakePage:
        def __init__(self): self.deleted = False
        def deleteLater(self): self.deleted = True

    fake_page = FakePage()
    monkeypatch.setattr(host, "_open_popup", lambda app_id, u, p=None: popup_calls.append((app_id, u, p)))

    host._prompt_signin("browser", url, fake_page)
    dlg = host._prompts["browser"]
    buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
    buttons["Open in Pop-up"].click()

    assert popup_calls == [("browser", url, fake_page)]
    assert fake_page.deleted is False
    assert opened == []


def test_signin_prompt_cancel_discards_unused_popup_page(tmp_path):
    from PySide6.QtWidgets import QPushButton
    _qt_app()
    host = _make_host(tmp_path, [])

    class FakePage:
        def __init__(self): self.deleted = False
        def deleteLater(self): self.deleted = True

    fake_page = FakePage()
    host._prompt_signin("browser", "https://accounts.google.com/o/oauth2/auth", fake_page)
    dlg = host._prompts["browser"]
    buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
    buttons["Cancel"].click()

    assert fake_page.deleted is True
    assert "browser" not in host._prompts
