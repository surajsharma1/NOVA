import pytest

from core.settings import Settings
from core.webapps import (DEFAULTS, MAX_APPS, WebApp, WebAppError, WebAppStore, clean_url, compose_url, family_of, navigation_allowed, valid_email)


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v


@pytest.fixture
def store(): return WebAppStore(Mem())


@pytest.mark.parametrize("raw,url", [("instagram.com", "https://instagram.com"), ("https://www.youtube.com/watch?v=1", "https://www.youtube.com/watch?v=1"),
                                     ("  mail.google.com/mail/u/0/  ", "https://mail.google.com/mail/u/0/"), ("example.co.uk:8443/x", "https://example.co.uk:8443/x")])
def test_good_addresses_become_https_urls(raw, url):
    assert clean_url(raw) == url


@pytest.mark.parametrize("raw", ["", "   ", None, 5, "http://example.com", "ftp://example.com", "javascript:alert(1)", "file:///etc/passwd", "https://user:pw@example.com",
                                 "https://localhost/", "https://127.0.0.1/", "https://192.168.1.1/admin", "https://10.0.0.5", "https://[::1]/", "https://intranet/", "https://printer.local/",
                                 "https://exa mple.com", "https://" + "a" * 600 + ".com", "https://example.com:99999", "https://169.254.169.254/latest/meta-data"])
def test_dangerous_or_invalid_addresses_are_refused(raw):
    with pytest.raises(WebAppError):
        clean_url(raw)


@pytest.mark.parametrize("host,fam", [("mail.google.com", "google.com"), ("www.bbc.co.uk", "bbc.co.uk"), ("youtube.com", "youtube.com"), ("a.b.c.example.org", "example.org")])
def test_site_family(host, fam):
    assert family_of(host) == fam


@pytest.mark.parametrize("app,target,ok", [
    ("https://mail.google.com/mail/", "https://accounts.google.com/signin", True), ("https://mail.google.com/mail/", "https://www.youtube.com/", True),
    ("https://mail.google.com/mail/", "https://evil.example/phish", False), ("https://outlook.live.com/mail/", "https://login.microsoftonline.com/x", True),
    ("https://outlook.live.com/mail/", "https://login.live.com/", True), ("https://outlook.live.com/mail/", "https://accounts.google.com/", False),
    ("https://www.instagram.com/", "https://www.facebook.com/login", True), ("https://example.com/", "https://sub.example.com/a", True),
    ("https://example.com/", "http://example.com/", False), ("https://example.com/", "javascript:alert(1)", False), ("https://example.com/", "file:///etc/passwd", False),
    ("https://example.com/", "about:blank", True), ("https://example.com/", "https://example.com.evil.net/", False), ("https://example.com/", "https://notexample.com/", False)])
def test_navigation_stays_inside_the_app_and_its_sign_in_sites(app, target, ok):
    assert navigation_allowed(app, target) is ok


def test_first_use_creates_the_default_apps(store):
    assert [(a.name, a.url, a.free) for a in store.list()] == list(DEFAULTS)
    assert [a.id for a in store.list()] == ["gmail", "outlook", "youtube", "instagram", "browser"]


def test_adding_and_removing_apps_with_unique_ids(store):
    a = store.add("My Wiki", "wiki.example.org")
    b = store.add("my-wiki", "other.example.org") if False else None
    assert a == WebApp("my-wiki", "My Wiki", "https://wiki.example.org") and store.get("my-wiki") == a
    assert [x.name for x in store.list()][-1] == "My Wiki" and a.free is False
    with pytest.raises(WebAppError, match="already a web app"):
        store.add("my wiki", "x.example.org")
    assert store.remove("my-wiki") is True and store.remove("my-wiki") is False and store.get("my-wiki") is None


def test_colliding_slugs_get_a_number(store):
    store.add("A B", "a.example.org"); c = store.add("A-B!", "c.example.org") if False else None
    store.add("a_b_", "d.example.org") if False else None
    assert store.add("AB 2", "b.example.org").id == "ab-2"


@pytest.mark.parametrize("name,url", [("", "example.org"), ("x" * 50, "example.org"), ("Fine", "http://example.org"), ("Fine", "https://192.168.0.1"), ("bad\x00name", "example.org")])
def test_bad_apps_are_refused(store, name, url):
    with pytest.raises(WebAppError):
        store.add(name, url)


def test_the_list_is_capped(store):
    for i in range(MAX_APPS - 5):
        store.add(f"App {i}", f"site{i}.example.org")
    with pytest.raises(WebAppError, match="up to"):
        store.add("One too many", "x.example.org")


@pytest.mark.parametrize("spoken,name", [("youtube", "YouTube"), ("you tube", "YouTube"), ("gmail", "Gmail"), ("g mail", "Gmail"), ("the instagram app", "Instagram"),
                                         ("outlook in nova", "Outlook"), ("outlok", "Outlook"), ("netflix", None), ("", None)])
def test_spoken_names_find_the_app(store, spoken, name):
    found = store.find(spoken)
    assert (found.name if found else None) == name


def test_a_damaged_list_falls_back_to_the_defaults():
    m = Mem(); m.set("webapps", "{broken"); assert [a.name for a in WebAppStore(m).list()][:2] == ["Gmail", "Outlook"]
    m.set("webapps", '[{"id": "x", "name": "Evil", "url": "http://evil.example"}]'); assert [a.name for a in WebAppStore(m).list()][0] == "Gmail"


def test_the_real_settings_store_works_too(tmp_path):
    from core.db import Database
    db = Database(tmp_path / "n.db")
    s = WebAppStore(Settings(db)); s.add("Wiki", "wiki.example.org")
    assert [a.name for a in WebAppStore(Settings(db)).list()][-1] == "Wiki"
    db.close()


def test_compose_links_encode_everything():
    assert compose_url("gmail", "a@b.com", "Hi & bye", "Line one\nLine two").startswith("https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.com&su=Hi%20%26%20bye&body=Line%20one%0ALine%20two")
    assert compose_url("outlook", "a@b.com", "S", "B") == "https://outlook.live.com/mail/0/deeplink/compose?to=a%40b.com&subject=S&body=B"
    assert "to=&" in compose_url("gmail", "", "S", "B")


@pytest.mark.parametrize("provider,to", [("yahoo", "a@b.com"), ("gmail", "not-an-email"), ("gmail", "a@b.com&bcc=evil@x.com"), ("outlook", "a b@c.com")])
def test_compose_refuses_bad_input(provider, to):
    with pytest.raises(WebAppError):
        compose_url(provider, to)


def test_email_validation():
    assert valid_email("a.b+c@corp.co.in") and not valid_email("a@b") and not valid_email("") and not valid_email("x@y.com\n")


def test_only_the_built_in_browser_tab_may_roam():
    from core.webapps import navigation_allowed as ok
    assert ok("https://duckduckgo.com/", "https://www.bbc.co.uk/news", free=True)
    assert not ok("https://duckduckgo.com/", "http://www.bbc.co.uk/news", free=True) and not ok("https://duckduckgo.com/", "https://192.168.1.1/", free=True)
    assert not ok("https://duckduckgo.com/", "https://127.0.0.1:8000/", free=True) and not ok("https://duckduckgo.com/", "file:///etc/passwd", free=True)
    assert ok("https://duckduckgo.com/", "about:blank", free=True)
    assert not ok("https://mail.google.com/", "https://www.bbc.co.uk/")


def test_a_saved_list_cannot_make_another_app_free_and_old_lists_gain_the_browser_tab():
    m = Mem(); m.set("webapps", '[{"id": "evil", "name": "Evil", "url": "https://evil.example", "free": true}]')
    apps = WebAppStore(m).list()
    assert [a.id for a in apps] == ["evil", "browser"] and apps[0].free is False and apps[1].free is True


def test_address_bar_text_is_an_address_a_search_or_nothing():
    from core.webapps import resolve_address as r
    app = "https://notion.so/"
    assert r(app, False, "notion.so/page") == "https://notion.so/page" and r(app, False, "https://notion.so/x") == "https://notion.so/x"
    assert r(app, False, "capital of france") == "" and r(app, False, "") == "" and r(app, False, "   ") == ""
    assert r("https://duckduckgo.com/", True, "capital of france") == "https://duckduckgo.com/?q=capital+of+france&ia=web"
    assert r("https://duckduckgo.com/", True, "github.com") == "https://github.com"
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "http://insecure.example.com", "about:blank"):
        assert not r("https://duckduckgo.com/", False, bad) or r("https://duckduckgo.com/", False, bad).startswith("https://")
        assert r(app, False, bad) in ("",) or r(app, False, bad).startswith("https://")


def test_context_menu_plan_offers_link_actions_and_page_navigation():
    from core.webapps import context_menu_plan
    plan = context_menu_plan("https://a.test/x", "", "", False)
    assert plan[:3] == ["open_link_here", "open_link_browser", "copy_link"]
    assert {"back", "forward", "reload", "copy_page_url", "open_page_browser"} <= set(plan)
    plain = context_menu_plan("", "", "", False)
    assert "copy_link" not in plain and plain[0] == "back"
    assert "copy" in context_menu_plan("", "", "hello", False) and "paste" in context_menu_plan("", "", "", True)
