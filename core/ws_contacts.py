"""Contacts for Google (People API: full read/write, labels, merge) and Microsoft (Graph: read only).
Every contact is normalised to one shape so the UI never needs to know which account it came from. The network goes through MailService.request."""
import re

from core.mail_oauth import MailError, provider
from core.workspace import GPEOPLE, GRAPH, qs

PEOPLE = "https://people.googleapis.com/v1"
GROUPS = f"{PEOPLE}/contactGroups"
READ_FIELDS = "names,emailAddresses,phoneNumbers,photos,memberships,organizations,birthdays,addresses,urls,biographies"
WRITE_FIELDS = "names,emailAddresses,phoneNumbers,organizations,birthdays,addresses,urls,biographies"
PAGE, MAX_PAGES, MAX_MULTI, MAX_TEXT, MAX_NOTES, MAX_MERGE = 1000, 5, 20, 300, 5000, 20
_RES = re.compile(r"people/[A-Za-z0-9_\-]{1,100}\Z")
_GROUP = re.compile(r"[A-Za-z0-9_\-]{1,100}\Z")
_BDAY = re.compile(r"(\d{4}|-)-(\d{2})-(\d{2})\Z")
_LISTS = (("emails", "emailAddresses"), ("phones", "phoneNumbers"), ("addresses", "addresses"), ("websites", "urls"))


def check_person(value) -> str:
    v = value if isinstance(value, str) else ""
    v = v if v.startswith("people/") else f"people/{v}"
    if not _RES.match(v):
        raise MailError("That contact isn't valid")
    return v


def check_group(value) -> str:
    v = str(value or "")
    v = v[len("contactGroups/"):] if v.startswith("contactGroups/") else v
    if not _GROUP.match(v):
        raise MailError("That label isn't valid")
    return v


def _text(value, limit=MAX_TEXT) -> str:
    t = " ".join(str(value or "").split())
    if len(t) > limit:
        raise MailError(f"That is too long (up to {limit} characters)")
    return t


def _first(rows, key="value") -> str:
    return ((rows or [{}])[0]).get(key, "") or ""


def _multi(rows, key="value") -> list:
    return [{"value": r.get(key, ""), "type": r.get("type") or r.get("formattedType") or ""} for r in rows or [] if r.get(key)]


def _birthday(p: dict) -> str:
    for b in p.get("birthdays") or []:
        d = b.get("date") or {}
        if d.get("month") and d.get("day"):
            return f"{d['year']:04d}-{d['month']:02d}-{d['day']:02d}" if d.get("year") else f"--{d['month']:02d}-{d['day']:02d}"
    return ""


def from_google(p: dict) -> dict:
    nm, org = (p.get("names") or [{}])[0], (p.get("organizations") or [{}])[0]
    photo = next((x.get("url", "") for x in p.get("photos") or [] if not x.get("default")), "")
    groups = [(m.get("contactGroupMembership") or {}).get("contactGroupId", "") for m in p.get("memberships") or []]
    return {"id": p.get("resourceName", ""), "etag": p.get("etag", ""), "name": nm.get("displayName", ""), "first": nm.get("givenName", ""),
            "last": nm.get("familyName", ""), "email": _first(p.get("emailAddresses")), "phone": _first(p.get("phoneNumbers")), "photo": photo,
            "emails": _multi(p.get("emailAddresses")), "phones": _multi(p.get("phoneNumbers")), "websites": _multi(p.get("urls")),
            "addresses": _multi(p.get("addresses"), "formattedValue"), "org": org.get("name", ""), "title": org.get("title", ""),
            "birthday": _birthday(p), "notes": _first(p.get("biographies")), "labels": [g for g in groups if g and g != "myContacts"],
            "starred": "starred" in groups}


def from_graph(c: dict) -> dict:
    emails = [{"value": e.get("address", ""), "type": ""} for e in c.get("emailAddresses") or [] if e.get("address")]
    phones = [{"value": v, "type": t} for v, t in ((c.get("mobilePhone") or "", "mobile"),) if v]
    return {"id": c.get("id", ""), "etag": "", "name": c.get("displayName", ""), "first": "", "last": "", "email": emails[0]["value"] if emails else "",
            "phone": phones[0]["value"] if phones else "", "photo": "", "emails": emails, "phones": phones, "websites": [], "addresses": [],
            "org": "", "title": "", "birthday": "", "notes": "", "labels": [], "starred": False}


def _fields(f: dict) -> dict:
    """The user's form values, validated, as the fields of a People API person."""
    if not isinstance(f, dict):
        raise MailError("That contact isn't valid")
    first, last = _text(f.get("first")), _text(f.get("last"))
    out: dict = {}
    if first or last:
        out["names"] = [{"givenName": first, "familyName": last}]
    for key, api_key in _LISTS:
        rows = f.get(key) or []
        if not isinstance(rows, list) or len(rows) > MAX_MULTI:
            raise MailError(f"Too many {key}")
        vals = [(_text(r.get("value") if isinstance(r, dict) else r), _text(r.get("type") if isinstance(r, dict) else "", 40)) for r in rows]
        vals = [(v, t) for v, t in vals if v]
        if key == "emails" and any("@" not in v for v, _ in vals):
            raise MailError("One of the email addresses isn't valid")
        if key == "addresses":
            out[api_key] = [{"formattedValue": v, **({"type": t} if t else {})} for v, t in vals]
        else:
            out[api_key] = [{"value": v, **({"type": t} if t else {})} for v, t in vals]
    org, title = _text(f.get("org")), _text(f.get("title"))
    out["organizations"] = [{"name": org, "title": title}] if org or title else []
    out["biographies"] = [{"value": _text(f.get("notes"), MAX_NOTES), "contentType": "TEXT_PLAIN"}] if _text(f.get("notes"), MAX_NOTES) else []
    bday = _text(f.get("birthday"), 10)
    if bday:
        m = _BDAY.match(bday)
        if not m or not (1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31):
            raise MailError("That birthday isn't valid")
        date = {"month": int(m[2]), "day": int(m[3]), **({"year": int(m[1])} if m[1] != "-" else {})}
        out["birthdays"] = [{"date": date}]
    else:
        out["birthdays"] = []
    if not (first or last or out["emailAddresses"] or out["phoneNumbers"] or out["organizations"]):
        raise MailError("Give the contact a name, email or phone")
    return out


class Contacts:
    def __init__(self, mail):
        self._m = mail

    def _call(self, name, method, url, body=None) -> dict:
        provider(name)
        return self._m.request(name, method, url, body)

    def _google(self, name: str) -> None:
        provider(name)
        if name != "google":
            raise MailError("Editing contacts is only available for Google accounts")

    # ---- read
    def list(self, name: str, query: str = "", label: str = "") -> list:
        provider(name)
        q = " ".join(str(query or "").lower().split())[:100]
        gid = check_group(label) if label else ""
        rows = self._google_rows(name) if name == "google" else self._graph_rows(name)
        rows = [r for r in rows if r["name"] or r["email"]]
        if gid:
            rows = [r for r in rows if gid in r["labels"] or (gid == "starred" and r["starred"])]
        if q:
            rows = [r for r in rows if q in " ".join([r["name"], r["org"], *(e["value"] for e in r["emails"]), *(p["value"] for p in r["phones"])]).lower()]
        return rows

    def _google_rows(self, name: str) -> list:
        rows, token = [], ""
        for _ in range(MAX_PAGES):
            params = {"personFields": READ_FIELDS, "pageSize": PAGE, "sortOrder": "LAST_NAME_ASCENDING"}
            if token:
                params["pageToken"] = token
            data = self._call(name, "GET", f"{GPEOPLE}?" + qs(params))
            rows += [from_google(p) for p in data.get("connections", [])]
            token = data.get("nextPageToken", "")
            if not token:
                break
        return rows

    def _graph_rows(self, name: str) -> list:
        data = self._call(name, "GET", f"{GRAPH}/me/contacts?" + qs({"$top": 200, "$select": "id,displayName,emailAddresses,mobilePhone"}))
        return [from_graph(c) for c in data.get("value", [])]

    def get(self, name: str, contact_id: str) -> dict:
        self._google(name)
        return from_google(self._call(name, "GET", f"{PEOPLE}/{check_person(contact_id)}?" + qs({"personFields": READ_FIELDS})))

    # ---- write
    def create(self, name: str, fields: dict) -> dict:
        self._google(name)
        return from_google(self._call(name, "POST", f"{PEOPLE}/people:createContact?" + qs({"personFields": READ_FIELDS}), _fields(fields)))

    def update(self, name: str, contact_id: str, fields: dict) -> dict:
        self._google(name)
        rn, body = check_person(contact_id), _fields(fields)
        etag = (fields.get("etag") if isinstance(fields, dict) else "") or self._call(name, "GET", f"{PEOPLE}/{rn}?" + qs({"personFields": "names"})).get("etag", "")
        url = f"{PEOPLE}/{rn}:updateContact?" + qs({"updatePersonFields": WRITE_FIELDS, "personFields": READ_FIELDS})
        return from_google(self._call(name, "PATCH", url, {**body, "etag": str(etag)}))

    def delete(self, name: str, contact_id: str) -> None:
        self._google(name)
        self._call(name, "DELETE", f"{PEOPLE}/{check_person(contact_id)}:deleteContact")

    def merge(self, name: str, ids: list) -> dict:
        """Fold the later contacts into the first: unions every list, keeps the first non-empty single value, then deletes the others."""
        self._google(name)
        if not isinstance(ids, list) or not 2 <= len(ids) <= MAX_MERGE or len(set(ids)) != len(ids):
            raise MailError("Choose two or more different contacts to merge")
        people = [self.get(name, i) for i in ids]
        head = people[0]

        def union(key):
            seen, out = set(), []
            for p in people:
                for r in p[key]:
                    k = r["value"].strip().lower()
                    if k not in seen:
                        seen.add(k)
                        out.append(r)
            return out
        pick = lambda key: next((p[key] for p in people if p[key]), "")   # noqa: E731
        notes = "\n".join(dict.fromkeys(p["notes"] for p in people if p["notes"]))[:MAX_NOTES]
        form = {"first": pick("first"), "last": pick("last"), "emails": union("emails"), "phones": union("phones"), "websites": union("websites"),
                "addresses": union("addresses"), "org": pick("org"), "title": pick("title"), "birthday": pick("birthday"), "notes": notes, "etag": head["etag"]}
        merged = self.update(name, head["id"], form)
        for other in people[1:]:
            self.delete(name, other["id"])
        return merged

    # ---- labels
    def labels(self, name: str) -> list:
        provider(name)
        if name != "google":
            return []
        data = self._call(name, "GET", f"{GROUPS}?" + qs({"pageSize": 200}))
        out = []
        for g in data.get("contactGroups", []):
            gid, kind = str(g.get("resourceName", "")).split("/", 1)[-1], g.get("groupType", "")
            if gid == "myContacts" or (kind == "SYSTEM_CONTACT_GROUP" and gid not in ("starred", "frequentlyContacted")):
                continue
            out.append({"id": gid, "name": g.get("formattedName") or g.get("name", ""), "count": g.get("memberCount", 0), "system": kind == "SYSTEM_CONTACT_GROUP"})
        return out

    def label_create(self, name: str, label: str) -> dict:
        self._google(name)
        g = self._call(name, "POST", GROUPS, {"contactGroup": {"name": _label_name(label)}})
        return {"id": str(g.get("resourceName", "")).split("/", 1)[-1], "name": g.get("name", ""), "count": 0, "system": False}

    def label_rename(self, name: str, gid: str, label: str) -> None:
        self._google(name)
        gid = check_group(gid)
        etag = self._call(name, "GET", f"{GROUPS}/{gid}?" + qs({"maxMembers": 0})).get("etag", "")
        self._call(name, "PUT", f"{GROUPS}/{gid}", {"contactGroup": {"name": _label_name(label), "etag": etag}})

    def label_delete(self, name: str, gid: str) -> None:
        self._google(name)
        self._call(name, "DELETE", f"{GROUPS}/{check_group(gid)}?" + qs({"deleteContacts": "false"}))

    def label_members(self, name: str, gid: str, add: list, remove: list) -> None:
        self._google(name)
        gid = check_group(gid)
        add, remove = [check_person(i) for i in add or []], [check_person(i) for i in remove or []]
        if not add and not remove or len(add) + len(remove) > 1000:
            raise MailError("Choose contacts to add or remove")
        body = {k: v for k, v in (("resourceNamesToAdd", add), ("resourceNamesToRemove", remove)) if v}
        self._call(name, "POST", f"{GROUPS}/{gid}/members:modify", body)


def _label_name(value) -> str:
    t = _text(value, 100)
    if not t:
        raise MailError("Give the label a name")
    return t
