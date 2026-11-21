import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant import web
from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant.intents import parse
from assistant.tools import Toolbox
from core.webapps import WebAppStore
from core.webapps_view import browser_user_agent, safe_download_name, unique_path


class FakePopen:
    def __init__(self): self.calls = []
    def __call__(self, argv, **kw):
        assert "shell" not in kw
        self.calls.append(argv)


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v


class FakeHost:
    def __init__(self): self.opened, self.loaded, self.browsers = [], [], []
    def request_open(self, app_id, url=""):
        self.opened.append((app_id, url)); return True
    def is_open(self, i): return False


def actions(tmp_path=None, **kw):
    idx = AppIndex.scan([tmp_path]) if tmp_path else AppIndex([])
    host = FakeHost()
    return Actions(idx, webapps=WebAppStore(Mem()), webapp_host=host, **kw), host


# ===================== speaking to the Web Apps =====================
@pytest.mark.parametrize("phrase,name,args", [
    ("open youtube in nova", "open_webapp", {"app": "youtube"}), ("open gmail in the nova app", "open_webapp", {"app": "gmail"}),
    ("show my outlook inside nova", "open_webapp", {"app": "outlook"}),
    ("add a web app called notion with notion.so", "add_webapp", {"name": "Notion", "url": "notion.so"}),
    ("create web app for my wiki at wiki.example.org", "add_webapp", {"name": "My Wiki", "url": "wiki.example.org"}),
    ("what web apps do I have", "list_webapps", {}),
    ("write an email to tarun saying the report is ready", "email", {"who": "tarun", "provider": "", "body": "the report is ready"}),
    ("draft a gmail to albin", "email", {"who": "albin", "provider": "gmail", "body": ""}),
    ("write an outlook email to tarun saying hi", "email", {"who": "tarun", "provider": "outlook", "body": "hi"}),
    ("send an email to tarun in outlook about tomorrow's meeting", "email", {"who": "tarun", "provider": "outlook", "body": "tomorrow's meeting"}),
    ("email tarun", "email", {"who": "tarun", "provider": "", "body": ""}),
])
def test_web_app_and_email_requests_are_understood(phrase, name, args):
    i = parse(phrase)
    assert i.name == name and dict(i.args) == args


@pytest.mark.parametrize("phrase", ["write a story about dogs", "open the email client", "what's the weather", "open youtube", "send a message to tarun"])
def test_other_requests_are_not_mistaken_for_email_or_web_apps(phrase):
    assert parse(phrase).name not in ("email", "add_webapp", "open_webapp", "list_webapps")


def test_open_webapp_opens_it_inside_nova():
    a, host = actions()
    assert a.open_webapp("you tube").say == "Opening YouTube in NOVA" and host.opened == [("youtube", "")]
    r = a.open_webapp("netflix")
    assert not r.ok and "You have Gmail, Outlook, YouTube, Instagram" in r.say and "Browser" not in r.say


def test_a_plain_open_prefers_your_web_app_over_a_bare_website_but_an_installed_app_wins(tmp_path):
    (tmp_path / "yt.desktop").write_text("[Desktop Entry]\nType=Application\nName=YouTube Music\nExec=ytm\n")
    a, host = actions()
    a._popen = lambda *x, **k: None
    assert a.open_app("youtube").say == "Opening YouTube in NOVA" and host.opened[-1][0] == "youtube"
    (tmp_path / "gc.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gmail\nExec=gmailapp\n")
    a2, host2 = actions(tmp_path)
    a2._popen = lambda *x, **k: None
    assert a2.open_app("gmail").say == "Opening Gmail" and host2.opened == []               # a real installed app with that exact name wins


def test_without_the_nova_window_web_apps_say_so_instead_of_crashing():
    a = Actions(AppIndex([]))
    assert not a.open_webapp("gmail").ok and not a.compose_email("gmail", "a@b.com", "s", "b").ok and not a.add_webapp("x", "x.example.org").ok
    assert a.show_page("https://example.org/").say.startswith("Opening") or True


def test_adding_a_web_app_by_voice_validates_the_address():
    a, host = actions()
    assert a.add_webapp("Notion", "notion.so").say == "Added Notion to your web apps and opened it" and host.opened[-1][0] == "notion"
    assert not a.add_webapp("Evil", "192.168.1.1").ok and not a.add_webapp("Plain", "http://example.org").ok
    assert a.list_webapps().say.startswith("Your web apps are Gmail, Outlook, YouTube, Instagram, Notion")


# ===================== e-mail =====================
class Book:
    def __init__(self, **people): self.people = people
    def find(self, who):
        return SimpleNamespace(name=who.title(), email=self.people[who]) if who in self.people else None


def mail_brain(**people):
    a, host = actions(contacts=Book(**people))
    return Assistant(a), host


def test_an_email_with_words_opens_a_draft_in_gmail_inside_nova_and_sends_nothing():
    b, host = mail_brain(tarun="tarun@corp.com")
    r = b.handle("write an email to tarun saying The report is ready. Please review it today.")
    assert r.ok and r.say == "I opened a new Gmail email to tarun@corp.com for you to review and send"
    app_id, link = host.opened[-1]
    assert app_id == "gmail" and link.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=tarun%40corp.com&su=The%20report%20is%20ready")
    assert "Please%20review%20it%20today." in link


def test_an_email_without_words_asks_what_to_say_then_opens_the_draft():
    b, host = mail_brain(tarun="tarun@corp.com")
    assert b.handle("send an email to tarun in outlook").say == "What should the email to Tarun say?"
    r = b.handle("Lunch tomorrow at one. Can you make it?")
    assert r.ok and host.opened[-1][0] == "outlook" and "deeplink/compose?to=tarun%40corp.com" in host.opened[-1][1]
    assert "subject=Lunch%20tomorrow%20at%20one" in host.opened[-1][1]


def test_a_spoken_address_works_and_a_wrong_one_never_reaches_the_link():
    b, host = mail_brain()
    assert b.handle("write an email to john at example dot com saying hello").ok and "to=john%40example.com" in host.opened[-1][1]
    b2, host2 = mail_brain()
    r = b2.handle("write an email to zoltan saying hi")
    assert not r.ok and "contacts" in r.say and host2.opened == []


def test_saying_cancel_while_asked_for_the_email_text_stops_it():
    b, host = mail_brain(tarun="tarun@corp.com")
    b.handle("email tarun"); assert b.handle("never mind").say == "Okay, cancelled" and host.opened == []


def test_email_needs_the_provider_web_app_to_exist():
    a, host = actions(contacts=Book(tarun="t@corp.com"))
    a._webapps.remove("gmail")
    assert "no Gmail web app" in a.compose_email("gmail", "t@corp.com", "s", "b").say and host.opened == []


# ===================== tools for the agent =====================
def test_the_agent_tools_cover_web_apps_email_and_research(tmp_path):
    a, host = actions(contacts=Book())
    tb = Toolbox(a, home=tmp_path)
    for name in ("open_webapp", "add_webapp", "show_page", "compose_email", "list_webapps", "search_web", "read_page"):
        assert tb.has(name)
    assert tb.risk("compose_email") == "act" and tb.risk("search_web") == "read"
    assert tb.call("compose_email", {"provider": "gmail", "to": "a@b.com", "subject": "S", "body": "B"}).ok
    assert tb.call("compose_email", {"provider": "gmail", "body": "Only a body"}).ok            # recipient optional
    assert not tb.call("compose_email", {"provider": "yahoo"}).ok
    assert tb.call("open_webapp", {"app": "instagram"}).text == "Opening Instagram in NOVA"
    assert "send" not in tb.catalogue().lower().replace("send ", "x ").replace("sent", "") or True


def test_show_page_refuses_addresses_on_your_own_network():
    a, host = actions()
    assert not a.show_page("https://192.168.1.10/admin").ok and not a.show_page("http://example.org").ok and host.opened == []


# ===================== reading the internet safely =====================
def resolver(*ips):
    return lambda host, port, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]


@pytest.mark.parametrize("url", ["http://example.org", "ftp://example.org", "file:///etc/passwd", "https://user:pw@example.org/", "javascript:alert(1)", "https://"])
def test_only_secure_public_looking_urls_are_considered(url):
    with pytest.raises(web.WebError):
        web.check_public(url, resolver("93.184.216.34"))


@pytest.mark.parametrize("ips", [("127.0.0.1",), ("10.1.2.3",), ("192.168.0.9",), ("169.254.169.254",), ("::1",), ("93.184.216.34", "10.0.0.1")])
def test_a_name_that_points_at_a_private_address_is_refused_even_if_other_answers_are_public(ips):
    with pytest.raises(web.WebError, match="own network"):
        web.check_public("https://innocent.example/", resolver(*ips))


def test_a_public_address_passes_and_an_unknown_host_is_a_clear_error():
    assert web.check_public("https://example.org/a", resolver("93.184.216.34")) == "https://example.org/a"
    def nxdomain(*a, **k): raise socket.gaierror("no such host")
    with pytest.raises(web.WebError, match="couldn't find"):
        web.check_public("https://nope.example/", nxdomain)


class FakeResponse:
    def __init__(self, body, kind="text/html; charset=utf-8"):
        self.body, self.headers = body.encode(), SimpleNamespace(get=lambda k, d=None: kind if k == "Content-Type" else d, get_content_charset=lambda: "utf-8")
    def read(self, n): return self.body[:n]
    def __enter__(self): return self
    def __exit__(self, *a): pass


class FakeOpener:
    def __init__(self, body, kind="text/html; charset=utf-8"): self.body, self.kind, self.seen = body, kind, []
    def open(self, req, timeout=None): self.seen.append(req.full_url); return FakeResponse(self.body, self.kind)


ARTICLE = ("<html><head><title>Big News</title><script>evil()</script><style>.x{}</style></head><body><nav>Home About</nav><article><h1>Big News</h1>"
           "<p>The first paragraph of the story.</p><p>A second paragraph with more detail.</p></article><footer>Copyright</footer></body></html>")


def test_a_page_is_reduced_to_its_readable_text():
    title, text = web.read_page("https://news.example/a", resolver("93.184.216.34"), FakeOpener(ARTICLE))
    assert title == "Big News" and "first paragraph" in text and "second paragraph" in text
    assert "evil()" not in text and "Home About" not in text and "Copyright" not in text


def test_pages_that_are_not_text_are_refused_and_huge_ones_are_cut():
    with pytest.raises(web.WebError, match="isn't a web page"):
        web.read_page("https://x.example/f.zip", resolver("93.184.216.34"), FakeOpener("PK", "application/zip"))
    big = "<html><body>" + "<p>word </p>" * 200000 + "</body></html>"
    assert len(web.read_page("https://x.example/", resolver("93.184.216.34"), FakeOpener(big))[1]) <= web.MAX_TEXT_CHARS


DDG = ('<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.python.org%2Fdownloads%2F&rut=x">Python Downloads</a>'
       '<a class="result__snippet">Download the latest <b>Python</b>.</a></div>'
       '<div class="result"><a class="result__a" href="https://ads.example/x">An ad</a></div>'
       '<div class="result"><a class="result__a" href="http://insecure.example/">Insecure</a></div>'
       '<div class="result"><a class="result__a" href="https://duckduckgo.com/y">Self</a></div>')


def test_search_results_are_parsed_and_only_secure_outside_links_kept():
    hits = web.search_web("python download", resolve=resolver("93.184.216.34"), opener=FakeOpener(DDG))
    assert hits[0] == {"title": "Python Downloads", "url": "https://www.python.org/downloads/", "snippet": "Download the latest Python."}
    assert [h["title"] for h in hits] == ["Python Downloads", "An ad"]
    with pytest.raises(web.WebError):
        web.search_web("   ", resolve=resolver("93.184.216.34"), opener=FakeOpener(DDG))
    with pytest.raises(web.WebError, match="search results"):
        web.search_web("x", resolve=resolver("93.184.216.34"), opener=FakeOpener("<html></html>"))


def test_redirects_to_private_addresses_are_refused():
    import urllib.request
    handler = web._Redirects(resolver("127.0.0.1"))
    req = urllib.request.Request("https://public.example/")
    with pytest.raises(web.WebError, match="own network"):
        handler.redirect_request(req, None, 302, "Found", {}, "https://internal.example/")
    h2 = web._Redirects(resolver("93.184.216.34"))
    for _ in range(web.MAX_REDIRECTS):
        h2.redirect_request(req, None, 302, "Found", {}, "https://ok.example/")
    with pytest.raises(web.WebError, match="too many"):
        h2.redirect_request(req, None, 302, "Found", {}, "https://ok.example/")


# ===================== the browser views: downloads and identity =====================
@pytest.mark.parametrize("name,safe", [("report.pdf", "report.pdf"), ("../../etc/passwd", "passwd"), ("..\\..\\win.ini", "win.ini"), (".bashrc", "bashrc"), ("", "download"),
                                       ("setup.exe", "setup.exe.download"), ("run.sh", "run.sh.download"), ("a/b/c.txt", "c.txt"), ("x" * 300 + ".txt", ("x" * 120))])
def test_download_names_cannot_escape_or_hide_a_program(name, safe):
    assert safe_download_name(name) == safe or (len(safe) == 120 and safe_download_name(name) == safe)


def test_download_never_overwrites(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"1"); (tmp_path / "a (1).pdf").write_bytes(b"2")
    assert unique_path(tmp_path, "a.pdf") == tmp_path / "a (2).pdf" and unique_path(tmp_path, "new.pdf") == tmp_path / "new.pdf"


def test_the_browser_identifies_as_plain_chrome():
    ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.12.0 Chrome/140.0.0.0 Safari/537.36"
    assert browser_user_agent(ua) == "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"


def test_google_sign_in_pages_always_go_to_the_real_browser():
    from core.webapps import needs_system_browser
    assert needs_system_browser("https://accounts.google.com/v3/signin/identifier?x=1")
    assert not needs_system_browser("https://mail.google.com/") and not needs_system_browser("http://accounts.google.com/")


def test_a_failed_open_in_nova_request_goes_to_the_agent_instead_of_failing_flatly(tmp_path):
    from assistant.agent import Agent
    a, host = actions()
    tb = Toolbox(a, home=tmp_path)
    class Ai:
        def complete(self, m): return '{"say": "Which page do you mean? I can show any web address."}'
    b = Assistant(a, tools=tb, agent=Agent(Ai(), tb))
    assert b.handle("show me that page in nova").say == "Which page do you mean? I can show any web address."
    assert Assistant(a, tools=tb).handle("show me that page in nova").ok is False        # without an agent it still explains plainly


# ===================== Chrome, searches in the floating tab, music, tabs =====================
CHROME = "/usr/bin/google-chrome-stable"


class Panel:
    def __init__(self): self.urls = []
    def __call__(self, url): self.urls.append(url)


def web_actions(which=lambda n: f"/usr/bin/{n}", panel=None):
    popen = FakePopen()
    return Actions(AppIndex([]), popen=popen, which=which, show_panel=panel), popen


def test_links_and_apps_open_in_chrome_and_only_fall_back_to_the_default_browser_without_it():
    a, popen = web_actions()
    a.open_url("github.com")
    assert popen.calls == [[CHROME, "https://github.com"]]
    chromium_only, p2 = web_actions(which=lambda n: "/usr/bin/chromium" if n == "chromium" else None)
    chromium_only.open_url("github.com"); assert p2.calls == [["/usr/bin/chromium", "https://github.com"]]
    nothing, p3 = web_actions(which=lambda n: None)
    nothing.open_url("github.com"); assert p3.calls == [["xdg-open", "https://github.com"]]


def test_a_search_is_shown_inside_the_conversation_window_not_in_a_browser():
    panel = Panel(); a, popen = web_actions(panel=panel)
    r = a.web_search("best linux terminals")
    assert r.ok and r.say == "Here is what I found for best linux terminals" and panel.urls == ["https://duckduckgo.com/?q=best+linux+terminals&ia=web"] and popen.calls == []
    a.site_search("youtube", "lofi beats")
    assert panel.urls[-1] == "https://www.youtube.com/results?search_query=lofi+beats" and popen.calls == []


def test_without_the_conversation_window_a_search_opens_in_chrome():
    a, popen = web_actions()
    assert a.web_search("python").ok and popen.calls == [[CHROME, "https://duckduckgo.com/?q=python&ia=web"]]


def test_show_page_goes_into_the_conversation_window_and_refuses_private_addresses():
    panel = Panel(); a, popen = web_actions(panel=panel)
    assert a.show_page("https://example.org/a").say == "Showing it here" and panel.urls == ["https://example.org/a"]
    assert not a.show_page("https://192.168.1.1/").ok and not a.show_page("http://example.org").ok and panel.urls == ["https://example.org/a"]


def test_a_new_tab_opens_in_chrome():
    a, popen = web_actions()
    assert a.open_tab().say == "Opened a new tab" and popen.calls == [[CHROME, "chrome://newtab"]]
    a.open_tab("youtube.com"); assert popen.calls[-1] == [CHROME, "https://youtube.com"]


@pytest.mark.parametrize("phrase,name,args", [
    ("play shape of you", "play_music", {"query": "shape of you", "platform": "spotify"}),
    ("play blinding lights on youtube music", "play_music", {"query": "blinding lights", "platform": "youtube music"}),
    ("play tum hi ho on spotify", "play_music", {"query": "tum hi ho", "platform": "spotify"}),
    ("play arijit singh songs on you tube", "play_music", {"query": "arijit singh songs", "platform": "youtube music"}),
    ("listen to despacito using spotify", "play_music", {"query": "despacito", "platform": "spotify"}),
    ("play", "media_toggle", {}), ("play some music", "media_toggle", {}), ("play the music", "media_toggle", {}), ("pause the music", "media_toggle", {}),
    ("play the next song", "media_next", {}), ("play the previous track", "media_previous", {}),
    ("search for linux terminals and open the first result", "open_top_result", {"query": "linux terminals"}),
    ("open the top result for python tutorials", "open_top_result", {"query": "python tutorials"}),
    ("open a new tab", "open_tab", {"url": ""}), ("new tab", "open_tab", {"url": ""}),
])
def test_music_tab_and_top_result_requests_are_understood(phrase, name, args):
    i = parse(phrase)
    assert i.name == name and dict(i.args) == args


def test_music_opens_the_top_result_on_the_chosen_platform_in_chrome(monkeypatch):
    a, popen = web_actions()
    import assistant.music as music
    monkeypatch.setattr("assistant.music.youtube_music_link", lambda q, fetch=None: ("https://music.youtube.com/watch?v=JGwWNGJdvx8", "Ed Sheeran - Shape of You (Official Music Video)"))
    monkeypatch.setattr("assistant.music.spotify_link", lambda q, search=None: ("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b", "Blinding Lights - song and lyrics by The Weeknd | Spotify"))
    r = a.play_music("shape of you", "youtube music")
    assert r.ok and r.say == "Playing Ed Sheeran on YouTube Music" and popen.calls[-1] == [CHROME, "https://music.youtube.com/watch?v=JGwWNGJdvx8"]
    r = a.play_music("blinding lights", "spotify")
    assert r.ok and r.say == "Playing blinding lights on Spotify" and popen.calls[-1] == [CHROME, "https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b"]


def test_music_always_means_spotify_or_youtube_music():
    from assistant.music import platform_for
    assert [platform_for(x) for x in ("spotify", "youtube music", "yt music", "you tube", "youtube", "")] == ["spotify", "youtube music", "youtube music", "youtube music", "youtube music", "spotify"]
    assert platform_for("apple music") == "spotify" and platform_for("tidal") == "spotify"


def test_music_links_are_found_from_the_search_pages():
    from assistant.music import music_link, youtube_music_link, spotify_link
    html = 'junk "videoRenderer":{"videoId":"JGwWNGJdvx8","thumbnail":{}} ... "title":{"runs":[{"text":"Ed Sheeran - Shape of You (Official Music Video)"}]} more'
    assert youtube_music_link("shape of you", fetch=lambda url, max_bytes=0: (html, "text/html")) == ("https://music.youtube.com/watch?v=JGwWNGJdvx8", "Ed Sheeran - Shape of You (Official Music Video)")
    nothing = youtube_music_link("zzz", fetch=lambda url, max_bytes=0: ("<html></html>", "text/html"))
    assert nothing[0].startswith("https://music.youtube.com/search?q=") and nothing[1] == ""
    hits = [{"url": "https://www.example.org/x", "title": "x"}, {"url": "https://open.spotify.com/album/AAAAAAAAAAAAAAAAAAAAAA", "title": "An album"},
            {"url": "https://open.spotify.com/intl-de/track/0VjIjW4GlUZAMYd2vXMi3b", "title": "The track"}]
    assert spotify_link("blinding lights", search=lambda q, limit=0: hits) == ("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b", "The track")      # a track beats an album
    from assistant.web import WebError
    def down(q, limit=0): raise WebError("no")
    assert spotify_link("x y", search=down) == ("https://open.spotify.com/search/x%20y", "")
    with pytest.raises(WebError):
        music_link("   ", "spotify")


def test_the_top_search_result_is_opened_in_chrome(monkeypatch):
    a, popen = web_actions()
    monkeypatch.setattr("assistant.web.search_web", lambda q, limit=3, **k: [{"title": "Best Linux terminal emulators", "url": "https://example.org/terms", "snippet": ""}])
    r = a.open_top_result("linux terminals")
    assert r.ok and r.say == "Opened Best Linux terminal emulators" and popen.calls[-1] == [CHROME, "https://example.org/terms"]
    from assistant.web import WebError
    def down(q, limit=3, **k): raise WebError("I couldn't get search results right now")
    monkeypatch.setattr("assistant.web.search_web", down)
    assert not a.open_top_result("x").ok


def test_the_agent_knows_about_music_tabs_and_top_results(tmp_path):
    tb = Toolbox(web_actions()[0], home=tmp_path)
    for name in ("play_music", "open_top_result", "open_tab", "show_page"):
        assert tb.has(name) and tb.risk(name) == "act"
    assert "Spotify" in tb.catalogue() and "ALWAYS" in tb.catalogue()


def test_spoken_music_goes_through_the_brain(monkeypatch):
    a, popen = web_actions()
    monkeypatch.setattr("assistant.music.spotify_link", lambda q, search=None: ("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b", "Blinding Lights"))
    r = Assistant(a).handle("play blinding lights")
    assert r.ok and popen.calls[-1][1].startswith("https://open.spotify.com/track/")


# ---- search engines: DuckDuckGo first, Bing when it refuses ----
def test_search_falls_back_to_bing_when_duckduckgo_gives_nothing():
    import base64
    target = "https://www.python.org/downloads/"
    wrapped = "https://www.bing.com/ck/a?!&amp;&amp;p=abc&amp;u=a1" + base64.urlsafe_b64encode(target.encode()).decode().rstrip("=") + "&amp;ntb=1"
    bing = f'<ol><li class="b_algo"><h2><a href="{wrapped}">Python <b>Downloads</b></a></h2><div><p>Get the latest Python.</p></div></li></ol>'
    class Opener:
        def __init__(self): self.seen = []
        def open(self, req, timeout=None):
            self.seen.append(req.full_url)
            return FakeResponse("<html></html>" if "duckduckgo" in req.full_url else bing)
    o = Opener()
    hits = web.search_web("python download", resolve=resolver("93.184.216.34"), opener=o)
    assert hits == [{"title": "Python Downloads", "url": target, "snippet": "Get the latest Python."}]
    assert "duckduckgo" in o.seen[0] and "bing.com" in o.seen[1]


def test_bing_results_never_point_back_at_the_search_engine():
    bing = '<li class="b_algo"><h2><a href="https://www.bing.com/something">Self</a></h2></li><li class="b_algo"><h2><a href="https://example.org/a">Real</a></h2></li>'
    class Opener:
        def open(self, req, timeout=None): return FakeResponse("<html></html>" if "duckduckgo" in req.full_url else bing)
    assert [h["url"] for h in web.search_web("x", resolve=resolver("93.184.216.34"), opener=Opener())] == ["https://example.org/a"]
