import email
from email import policy

import pytest

from core.mail_mime import (build_message, forward_text, message_id, one_line, parse_addresses, prefixed, quote_text, references,
                            safe_filename, text_to_html, unsubscribe_links)
from core.mail_oauth import MailError


def parse(raw):
    return email.message_from_bytes(raw, policy=policy.default)


def test_parse_addresses_handles_names_lists_and_garbage():
    assert parse_addresses('Ann Lee <ann@x.com>, bob@y.org') == [("Ann Lee", "ann@x.com"), ("", "bob@y.org")]
    assert parse_addresses(["a@x.com", "b@x.com"]) == [("", "a@x.com"), ("", "b@x.com")]
    assert parse_addresses("") == []
    for bad in ("nope", "a@b", "a@x.com, nope", "a@x.com\r\nBcc: z@z.com"):
        with pytest.raises(MailError):
            parse_addresses(bad)
    with pytest.raises(MailError, match="Too many"):
        parse_addresses(",".join(f"u{i}@x.com" for i in range(101)))


@pytest.mark.parametrize("value", ["a\nb", "a\rb", "a\x00b", "x" * 400])
def test_one_line_refuses_injection_and_length(value):
    with pytest.raises(MailError):
        one_line(value, "subject")


def test_message_has_text_and_html_alternatives():
    m = parse(build_message("me@x.com", [("", "bob@x.com")], "Hello", "line1\n> quoted", cc=[("", "c@x.com")], bcc=[("", "d@x.com")]))
    assert m["To"] == "bob@x.com" and m["Cc"] == "c@x.com" and m["Bcc"] == "d@x.com" and m["From"] == "me@x.com"
    assert m.get_content_type() == "multipart/alternative"
    assert "line1" in m.get_body(("plain",)).get_content() and "<blockquote>" in m.get_body(("html",)).get_content()


def test_non_ascii_subject_names_and_filenames_roundtrip():
    raw = build_message("", [("Zoë Müller", "z@x.com")], "Grüße 日本語", "héllo",
                        attachments=[{"name": "résumé 日本.txt", "mime": "text/plain", "data": b"data"}])
    assert b"Gr\xc3" not in raw.split(b"\n\n")[0]                    # the header block is pure ASCII (encoded words)
    m = parse(raw)
    assert m["Subject"] == "Grüße 日本語" and "Zoë Müller" in str(m["To"])
    assert m.get_content_type() == "multipart/mixed"
    att = list(m.iter_attachments())[0]
    assert att.get_filename() == "résumé 日本.txt" and att.get_content() == "data"


def test_threading_headers_and_validation():
    m = parse(build_message("", [("", "a@x.com")], "Re: x", "b", in_reply_to="<abc@mail.x>", refs="<one@x> <abc@mail.x>"))
    assert m["In-Reply-To"] == "<abc@mail.x>" and m["References"] == "<one@x> <abc@mail.x>"
    for bad in ("abc", "<a b>", "<a>\n<b>"):
        with pytest.raises(MailError):
            message_id(bad)
    with pytest.raises(MailError):
        references("<ok@x> bad")


def test_header_injection_is_rejected_everywhere():
    with pytest.raises(MailError):
        build_message("", [("", "a@x.com")], "s\r\nBcc: evil@x.com", "b")
    with pytest.raises(MailError):
        build_message("", [("", "a@x.com")], "s", "b", in_reply_to="<a@x>\r\nBcc: e@x.com")
    with pytest.raises(MailError):
        build_message("me@x.com\nBcc: e@x.com", [("", "a@x.com")], "s", "b")


def test_needs_a_recipient_and_caps_attachments():
    with pytest.raises(MailError, match="recipient"):
        build_message("", [], "s", "b")
    big = {"name": "a.bin", "data": b"0" * (13 * 1024 * 1024)}
    with pytest.raises(MailError, match="25 MB"):
        build_message("", [("", "a@x.com")], "s", "b", attachments=[big, big])


def test_filenames_are_sanitised():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("..\\x\\evil.exe") == "evil.exe.download"
    assert safe_filename(".hidden") == "hidden" and safe_filename("") == "attachment"
    assert safe_filename("a‮gnp.exe") == "agnp.exe.download" and safe_filename("a:b?.txt") == "a_b_.txt"


def test_quoting_prefixes_and_unsubscribe():
    assert prefixed("Re: x", "Re") == "Re: x" and prefixed("x", "Fwd") == "Fwd: x" and prefixed("RE:x", "Re") == "RE:x"
    assert quote_text("Ann", "Mon", "a\n\nb") == "On Mon, Ann wrote:\n> a\n>\n> b"
    assert "Forwarded message" in forward_text({"from": "A", "date": "D", "subject": "S", "to": "T"}, " body ")
    assert unsubscribe_links("<mailto:u@x.com>, <https://x.com/u?id=1>") == {"url": "https://x.com/u?id=1", "mailto": "mailto:u@x.com"}
    assert unsubscribe_links("<http://x.com>") == {"url": "", "mailto": ""}
    assert "&lt;b&gt;" in text_to_html("<b>")
