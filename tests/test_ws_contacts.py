import json

import pytest

from core.mail import MailService
from core.mail_oauth import MailError
from core.ws_contacts import Contacts
from tests.test_workspace import FakeHttp, Mem

P = "https://people.googleapis.com/v1"
PERSON = {"resourceName": "people/c1", "etag": "e1", "names": [{"displayName": "Ada Lovelace", "givenName": "Ada", "familyName": "Lovelace"}],
          "emailAddresses": [{"value": "ada@x.io", "type": "work"}, {"value": "ada@home.io"}], "phoneNumbers": [{"value": "+1 555"}],
          "photos": [{"url": "https://p/a.jpg"}], "organizations": [{"name": "Analytical", "title": "Countess"}], "birthdays": [{"date": {"month": 12, "day": 10}}],
          "biographies": [{"value": "first programmer"}], "memberships": [{"contactGroupMembership": {"contactGroupId": "g1"}}, {"contactGroupMembership": {"contactGroupId": "starred"}},
                                                                          {"contactGroupMembership": {"contactGroupId": "myContacts"}}]}


@pytest.fixture
def cs():
    secrets, http = Mem(), FakeHttp()
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    for n in ("google", "microsoft"):
        secrets.set(f"mail_{n}_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))
    return Contacts(mail), http


def test_list_normalises_all_fields_and_filters(cs):
    c, http = cs
    http.on("GET", P + "/people/me/connections?", body={"connections": [PERSON, {"resourceName": "people/c2", "names": [{"displayName": "Bob"}]}]})
    rows = c.list("google")
    ada = rows[0]
    assert ada["photo"] == "https://p/a.jpg" and ada["labels"] == ["g1", "starred"] and ada["starred"] and ada["birthday"] == "--12-10"
    assert [e["value"] for e in ada["emails"]] == ["ada@x.io", "ada@home.io"] and ada["org"] == "Analytical" and ada["notes"] == "first programmer"
    assert [r["name"] for r in c.list("google", query="HOME.io")] == ["Ada Lovelace"]
    assert [r["name"] for r in c.list("google", label="g1")] == ["Ada Lovelace"]
    assert [r["name"] for r in c.list("google", label="starred")] == ["Ada Lovelace"]


def test_microsoft_list_is_read_only(cs):
    c, http = cs
    http.on("GET", "https://graph.microsoft.com/v1.0/me/contacts?", body={"value": [{"id": "m1", "displayName": "Mo", "emailAddresses": [{"address": "mo@x.io"}], "mobilePhone": "1"}]})
    assert c.list("microsoft")[0]["email"] == "mo@x.io"
    assert c.labels("microsoft") == []
    with pytest.raises(MailError):
        c.create("microsoft", {"first": "A"})


def test_create_builds_people_body(cs):
    c, http = cs
    http.on("POST", P + "/people:createContact", body=PERSON)
    c.create("google", {"first": " Ada ", "last": "Lovelace", "emails": [{"value": "ada@x.io", "type": "work"}], "birthday": "1815-12-10", "notes": "n", "org": "Co"})
    b = http.calls[-1]["body"]
    body = json.loads(b) if isinstance(b, str) else b
    assert body["names"] == [{"givenName": "Ada", "familyName": "Lovelace"}] and body["emailAddresses"] == [{"value": "ada@x.io", "type": "work"}]
    assert body["birthdays"] == [{"date": {"month": 12, "day": 10, "year": 1815}}] and body["organizations"] == [{"name": "Co", "title": ""}]


@pytest.mark.parametrize("fields", [{}, {"first": "A", "emails": [{"value": "nope"}]}, {"first": "A", "birthday": "13-45"}, {"first": "A", "birthday": "2020-13-01"},
                                    {"first": "A" * 400}, {"first": "A", "phones": [{"value": "1"}] * 25}, "x"])
def test_create_validates(cs, fields):
    with pytest.raises(MailError):
        cs[0].create("google", fields)


def test_update_fetches_etag_and_patches(cs):
    c, http = cs
    http.on("GET", P + "/people/c1?", body={"etag": "fresh"})
    http.on("PATCH", P + "/people/c1:updateContact?", body=PERSON)
    c.update("google", "people/c1", {"first": "Ada"})
    patch = http.calls[-1]
    assert "updatePersonFields=" in patch["url"] and "fresh" in str(patch["body"])


@pytest.mark.parametrize("bad", ["", "people/../x", "people/a b", "a/b", None, 5])
def test_ids_are_validated(cs, bad):
    with pytest.raises(MailError):
        cs[0].delete("google", bad)


def test_delete_accepts_bare_id(cs):
    c, http = cs
    http.on("DELETE", P + "/people/c9:deleteContact")
    c.delete("google", "c9")


def test_labels_hide_myContacts_and_keep_starred(cs):
    c, http = cs
    http.on("GET", P + "/contactGroups?", body={"contactGroups": [
        {"resourceName": "contactGroups/myContacts", "groupType": "SYSTEM_CONTACT_GROUP"}, {"resourceName": "contactGroups/starred", "groupType": "SYSTEM_CONTACT_GROUP", "formattedName": "Starred", "memberCount": 2},
        {"resourceName": "contactGroups/family", "groupType": "SYSTEM_CONTACT_GROUP"}, {"resourceName": "contactGroups/g1", "groupType": "USER_CONTACT_GROUP", "name": "Work", "memberCount": 5}]})
    assert [(x["id"], x["name"], x["system"]) for x in c.labels("google")] == [("starred", "Starred", True), ("g1", "Work", False)]


def test_label_crud_and_members(cs):
    c, http = cs
    http.on("POST", P + "/contactGroups/g1/members:modify")
    http.on("POST", P + "/contactGroups", body={"resourceName": "contactGroups/g2", "name": "Fam"})
    http.on("GET", P + "/contactGroups/g2?", body={"etag": "ge"})
    http.on("PUT", P + "/contactGroups/g2")
    http.on("DELETE", P + "/contactGroups/g2?")
    assert c.label_create("google", " Fam ")["id"] == "g2"
    c.label_rename("google", "g2", "Family")
    assert "ge" in str(http.calls[-1]["body"]) and "Family" in str(http.calls[-1]["body"])
    c.label_delete("google", "g2")
    assert "deleteContacts=false" in http.calls[-1]["url"]
    c.label_members("google", "g1", ["people/c1"], ["c2"])
    assert "people/c2" in str(http.calls[-1]["body"])
    with pytest.raises(MailError):
        c.label_members("google", "g1", [], [])
    with pytest.raises(MailError):
        c.label_create("google", "  ")


def test_merge_unions_and_deletes_others(cs):
    c, http = cs
    http.on("GET", P + "/people/c1?", body=PERSON)
    http.on("GET", P + "/people/c2?", body={"resourceName": "people/c2", "etag": "e2", "names": [{"givenName": "Ada"}], "emailAddresses": [{"value": "ADA@x.io"}, {"value": "new@x.io"}], "phoneNumbers": [{"value": "+2"}]})
    http.on("PATCH", P + "/people/c1:updateContact?", body=PERSON)
    http.on("DELETE", P + "/people/c2:deleteContact")
    c.merge("google", ["people/c1", "people/c2"])
    patch = next(x for x in http.calls if x["method"] == "PATCH")
    body = json.loads(patch["body"]) if isinstance(patch["body"], str) else patch["body"]
    assert [e["value"] for e in body["emailAddresses"]] == ["ada@x.io", "ada@home.io", "new@x.io"] and len(body["phoneNumbers"]) == 2
    assert http.calls[-1]["method"] == "DELETE"
    with pytest.raises(MailError):
        c.merge("google", ["people/c1"])
