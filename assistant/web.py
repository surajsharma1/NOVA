"""Looking things up on the internet for Nova: search, and reading a page as plain text. Everything here is read-only.

Safety: https only; the address is resolved first and refused unless EVERY result is a public address (so a web page can never make Nova
fetch something on your own network or your cloud metadata service); redirects are re-checked at every hop; size and time are capped; and the
text handed back is clearly just text — it can never run anything."""
import base64
import html as htmllib
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

MAX_BYTES, TIMEOUT_S, MAX_REDIRECTS = 800_000, 10, 4
MAX_TEXT_CHARS = 6000
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
_SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "iframe", "template"}
_BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article", "blockquote"}


class WebError(Exception):
    """Message is safe to say aloud."""


def check_public(url: str, resolve=socket.getaddrinfo) -> str:
    """The url if it is https to a public host, else WebError."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise WebError("That isn't a valid web address") from None
    if parts.scheme != "https" or not host or parts.username or parts.password:
        raise WebError("I only read secure web pages")
    try:
        infos = resolve(host, port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        raise WebError("I couldn't find that website") from None
    addresses = {info[4][0] for info in infos}
    if not addresses or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise WebError("I won't open addresses on your own network")
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, resolve):
        super().__init__()
        self._resolve, self._hops = resolve, 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > MAX_REDIRECTS:
            raise WebError("That page redirected too many times")
        check_public(newurl, self._resolve)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, resolve=socket.getaddrinfo, opener=None, max_bytes: int = MAX_BYTES) -> tuple:
    check_public(url, resolve)
    opener = opener or urllib.request.build_opener(_Redirects(resolve))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5", "Accept-Language": "en"})
    try:
        with opener.open(req, timeout=TIMEOUT_S) as r:
            kind = (r.headers.get("Content-Type") or "").lower()
            if kind and not any(t in kind for t in ("html", "text/plain", "xml")):
                raise WebError("That isn't a web page I can read")
            data = r.read(max_bytes)
            charset = r.headers.get_content_charset() or "utf-8"
    except WebError:
        raise
    except urllib.error.HTTPError as e:
        raise WebError(f"The site answered with an error ({e.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise WebError("I couldn't reach that site") from None
    return data.decode(charset, errors="replace"), kind


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self._in_title, self._skip, self.parts = "", False, 0, []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in _SKIP:
            self._skip += 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in _SKIP and self._skip:
            self._skip -= 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.parts.append(data)


def page_text(html: str) -> tuple:
    """(title, readable text) of an HTML page: scripts, menus and footers dropped, paragraphs kept."""
    p = _Text()
    try:
        p.feed(html)
    except Exception:                                      # noqa: BLE001 — broken HTML still yields what was parsed
        pass
    lines = [re.sub(r"\s+", " ", l).strip() for l in "".join(p.parts).split("\n")]
    text = "\n".join(l for l in lines if len(l) > 2)
    return re.sub(r"\s+", " ", p.title).strip(), text[:MAX_TEXT_CHARS]


def read_page(url: str, resolve=socket.getaddrinfo, opener=None) -> tuple:
    """(title, text) of the page at `url`. Raises WebError."""
    html, kind = _get(url, resolve, opener)
    if "html" not in kind and "<html" not in html[:2000].lower():
        return "", re.sub(r"\s+", " ", html)[:MAX_TEXT_CHARS]
    title, text = page_text(html)
    if not text:
        raise WebError("That page has no text I can read")
    return title, text


class _Results(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self._cur, self._field = [], None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "a" and "result__a" in cls:
            href = a.get("href") or ""
            target = parse_qs(urlsplit(href).query).get("uddg", [href])[0]
            self._cur = {"title": "", "url": unquote(target), "snippet": ""}
            self.items.append(self._cur)
            self._field = "title"
        elif tag in ("a", "div") and "result__snippet" in cls and self._cur is not None:
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "div") and self._field:
            self._field = None

    def handle_data(self, data):
        if self._cur is not None and self._field:
            self._cur[self._field] += data


def _bing_target(href: str) -> str:
    """Bing wraps results as bing.com/ck/a?…&u=a1<base64 of the real address>: unwrap it."""
    href = htmllib.unescape(href)
    u = parse_qs(urlsplit(href).query).get("u", [""])[0]
    if u.startswith("a1"):
        try:
            return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            return ""
    return href


def _search_bing(q: str, resolve, opener) -> list:
    html, _ = _get(f"https://www.bing.com/search?q={quote_plus(q)}&setlang=en", resolve, opener)
    out = []
    for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]*href="([^"]+)"[^>]*>(.*?)</a>(.*?)</li>', html, re.S):
        snippet = re.search(r"<p[^>]*>(.*?)</p>", m.group(3), re.S)
        out.append({"title": " ".join(htmllib.unescape(re.sub(r"<[^>]+>", "", m.group(2))).split()), "url": _bing_target(m.group(1)),
                    "snippet": " ".join(htmllib.unescape(re.sub(r"<[^>]+>", "", snippet.group(1))).split()) if snippet else ""})
    return out


def _search_ddg(q: str, resolve, opener) -> list:
    html, _ = _get(f"https://html.duckduckgo.com/html/?q={quote_plus(q)}", resolve, opener)
    p = _Results()
    p.feed(html)
    return [{"title": " ".join(i["title"].split()), "url": i["url"], "snippet": " ".join(i["snippet"].split())} for i in p.items]


def search_web(query: str, limit: int = 6, resolve=socket.getaddrinfo, opener=None) -> list:
    """[{"title", "url", "snippet"}] from DuckDuckGo's plain HTML results, or from Bing when DuckDuckGo gives nothing (it rate-limits). Raises WebError."""
    q = " ".join(query.split())[:200]
    if not q:
        raise WebError("What should I search for?")
    out = []
    for engine in (_search_ddg, _search_bing):
        try:
            hits = engine(q, resolve, opener)
        except WebError:
            continue
        for h in hits:
            host = urlsplit(h["url"]).netloc.lower()
            if h["title"] and h["url"].startswith("https://") and not host.endswith(("duckduckgo.com", "bing.com", "microsoft.com")) and h not in out:
                out.append(h)
        if out:
            break
    if not out:
        raise WebError("I couldn't get search results right now")
    return out[:limit]
