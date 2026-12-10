import pytest

from core.mail_html import clean_css, safe_link, sanitize


def body(markup, **kw):
    return sanitize(markup, **kw)["html"]


@pytest.mark.parametrize("bad", ["<script>alert(1)</script>", "<iframe src='https://x'></iframe>", "<object data=x></object>",
                                 "<svg onload=alert(1)><script>x</script></svg>", "<form action=x><input name=a><button>go</button></form>"])
def test_dangerous_elements_are_removed(bad):
    out = body("<p>keep</p>" + bad)
    assert "keep" in out
    for token in ("alert", "<script", "<iframe", "<object", "<svg", "<form", "<input", "<button"):
        assert token not in out.split("</head>")[1]


def test_event_handlers_and_unknown_attributes_are_dropped():
    out = body('<div onclick="x()" id="a" class="b"><img src="data:image/png;base64,AAAA" onerror="x()"></div>')
    assert "onclick" not in out and "onerror" not in out and 'id="a"' not in out


@pytest.mark.parametrize("href", ["javascript:alert(1)", " JaVa\nScript:alert(1)", "data:text/html,x", "vbscript:x", "/relative", "file:///etc/passwd"])
def test_unsafe_links_get_no_target(href):
    out = body(f'<a href="{href}">x</a>')
    assert "data-href" not in out and 'href="#"' in out


def test_links_never_navigate_and_keep_the_real_url_for_the_browser():
    out = body('<a href="https://example.com/a?b=1&c=2" target="_self">go</a>')
    assert 'href="#"' in out and 'data-href="https://example.com/a?b=1&amp;c=2"' in out and "noopener" in out and "target" not in out
    assert 'data-href="mailto:a@b.com"' in body('<a href="mailto:a@b.com">m</a>')
    assert safe_link("https://x.com") and not safe_link("javascript:1") and not safe_link("x" * 5000)


def test_remote_images_are_blocked_by_default_and_counted():
    res = sanitize('<img src="https://t.example/p.png" alt="logo"><img src="http://t.example/q.png">')
    assert "t.example" not in res["html"] and res["blockedImages"] == 2
    assert "img-src data:; style-src" in res["html"]


def test_images_load_on_request_but_trackers_never_do():
    res = sanitize('<img src="https://t.example/p.png" alt="a"><img src="https://t.example/pixel.gif" width="1" height="1">', allow_images=True)
    assert res["html"].count("<img") == 1 and "pixel.gif" not in res["html"] and "no-referrer" in res["html"]
    assert "https:" in res["html"].split("<body>")[0]


def test_cid_and_data_images_are_inlined_safely():
    res = sanitize('<img src="cid:abc"><img src="cid:zzz"><img src="data:image/svg+xml;base64,AAAA"><img src="data:image/png;base64,iVBOR">',
                   cids={"abc": "data:image/png;base64,QUJD"})
    assert "QUJD" in res["html"] and "svg" not in res["html"] and "iVBOR" in res["html"] and res["html"].count("<img") == 2


def test_css_cannot_fetch_or_execute():
    out = body('<div style="background:url(https://t.example/x.png);color:red">a</div><style>@import url(x.css);p{background:URL( "y" );color:blue}</style>')
    assert "t.example" not in out and "@import" not in out and "url(" not in out.lower() and "color:red" in out and "color:blue" in out
    assert "url(" not in clean_css("ur/**/l(x) u" + "rl(" + "rl(x))").lower().replace(" ", "")


def test_text_is_escaped_and_output_is_a_csp_document():
    out = body("<p>1 &lt; 2 <b>bold</b></p>")
    assert "1 &lt; 2" in out and "<b>bold</b>" in out and "Content-Security-Policy" in out and "default-src 'none'" in out


def test_garbage_input_does_not_raise():
    assert "<html" in body("<<<>>><a href=><img src=\"\"" + "<div>" * 50)
    assert "<html" in sanitize(None)["html"]
