"""Google Drive file operations beyond browsing: create, upload, rename, move, copy, star, trash, share and details.
Pure logic over a `call(method, url, body=None, headers=None, raw=None)` function that carries the Google token, so tests mock the HTTP layer."""
import base64
import binascii
import json
import re
import secrets
import time
from urllib.parse import urlencode

from core.mail_oauth import MailError
from core.workspace import check_id

GDRIVE = "https://www.googleapis.com/drive/v3/files"
GUPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_G = "application/vnd.google-apps."
KINDS = {_G + "folder": "folder", _G + "document": "doc", _G + "spreadsheet": "sheet", _G + "presentation": "slides"}
CREATE_MIME = {"folder": _G + "folder", "doc": _G + "document", "sheet": _G + "spreadsheet"}
ITEM_FIELDS = ("id,name,mimeType,modifiedTime,size,webViewLink,starred,shared,trashed,parents,thumbnailLink,iconLink,"
               "owners(displayName,emailAddress)")
LIST_FIELDS = f"nextPageToken,files({ITEM_FIELDS})"
DETAIL_FIELDS = ("id,name,mimeType,modifiedTime,createdTime,size,webViewLink,starred,shared,trashed,parents,thumbnailLink,description,"
                 "owners(displayName,emailAddress),lastModifyingUser(displayName),capabilities(canEdit,canShare)")
MAX_UPLOAD = 20 * 1024 * 1024            # a soft cap: uploads travel through the bridge as base64 chunks
MAX_CHUNK = 4 * 1024 * 1024
MAX_PENDING = 3
UPLOAD_TTL = 600
ROLES = {"reader", "commenter", "writer"}
EXPORTS = {"pdf": ("application/pdf", ".pdf"), "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
           "txt": ("text/plain", ".txt"), "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
           "csv": ("text/csv", ".csv"), "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx")}
EXPORT_BY_KIND = {"doc": ("pdf", "docx", "txt"), "sheet": ("pdf", "xlsx", "csv"), "slides": ("pdf", "pptx")}
_EMAIL = re.compile(r"[^@\s,;<>]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}\Z")
_UPLOAD_ID = re.compile(r"[A-Za-z0-9_\-]{8,64}\Z")
_MIME = re.compile(r"[A-Za-z0-9.+\-]{1,60}/[A-Za-z0-9.+\-]{1,100}\Z")
_CTRL = re.compile(r"[\x00-\x1f\x7f/\\]")


def clean_name(value, what: str = "name") -> str:
    name = " ".join(_CTRL.sub(" ", str(value or "")).split())[:255]
    if not name:
        raise MailError(f"Give it a {what}")
    return name


def drive_file(f: dict) -> dict:
    """One Drive item as the UI wants it."""
    kind = KINDS.get(f.get("mimeType", ""), "file")
    owner = (f.get("owners") or [{}])[0]
    return {"id": f.get("id", ""), "name": f.get("name", ""), "kind": kind, "isFolder": kind == "folder", "modified": f.get("modifiedTime", ""),
            "size": int(f["size"]) if str(f.get("size", "")).isdigit() else 0, "link": f.get("webViewLink", ""), "mime": f.get("mimeType", ""),
            "starred": bool(f.get("starred")), "shared": bool(f.get("shared")), "trashed": bool(f.get("trashed")),
            "parent": (f.get("parents") or [""])[0], "thumbnail": f.get("thumbnailLink", ""), "owner": owner.get("displayName") or owner.get("emailAddress", "")}


def permission_row(p: dict) -> dict:
    return {"id": p.get("id", ""), "type": p.get("type", ""), "role": p.get("role", ""), "email": p.get("emailAddress", ""), "name": p.get("displayName", "")}


class DriveOps:
    def __init__(self, call, clock=time.monotonic):
        self._call, self._clock = call, clock
        self._uploads: dict = {}

    def _file_url(self, file_id: str, **params) -> str:
        return f"{GDRIVE}/{check_id(file_id)}" + (f"?{urlencode(params)}" if params else "")

    def _patch(self, file_id: str, body: dict, **params) -> dict:
        return drive_file(self._call("PATCH", self._file_url(file_id, supportsAllDrives="true", fields=ITEM_FIELDS, **params), body))

    # ---- details
    def get(self, file_id: str) -> dict:
        f = self._call("GET", self._file_url(file_id, fields=DETAIL_FIELDS))
        out = drive_file(f)
        parent = out["parent"]
        location = "My Drive"
        if parent:
            try:
                location = self._call("GET", self._file_url(parent, fields="id,name")).get("name") or "My Drive"
            except MailError:
                location = "Shared folder"
        who = f.get("lastModifyingUser") or {}
        return {**out, "location": location, "created": f.get("createdTime", ""), "description": f.get("description", ""),
                "modifiedBy": who.get("displayName", ""), "canEdit": bool((f.get("capabilities") or {}).get("canEdit", True)),
                "exports": list(EXPORT_BY_KIND.get(out["kind"], ()))}

    # ---- create / organise
    def create(self, kind: str, name: str, parent: str = "") -> dict:
        if kind not in CREATE_MIME:
            raise MailError("Choose folder, document or spreadsheet")
        body = {"name": clean_name(name), "mimeType": CREATE_MIME[kind]}
        if parent and parent != "root":
            body["parents"] = [check_id(parent)]
        return drive_file(self._call("POST", f"{GDRIVE}?" + urlencode({"fields": ITEM_FIELDS}), body))

    def rename(self, file_id: str, name: str) -> dict:
        return self._patch(file_id, {"name": clean_name(name)})

    def move(self, file_id: str, destination: str) -> dict:
        dest = "root" if destination in ("", "root") else check_id(destination)
        if dest == file_id:
            raise MailError("A folder can't be moved into itself")
        current = self._call("GET", self._file_url(file_id, fields="parents"))
        old = ",".join(check_id(p) for p in current.get("parents", []))
        params = {"addParents": dest}
        if old:
            params["removeParents"] = old
        return self._patch(file_id, {}, **params)

    def copy(self, file_id: str, name: str = "") -> dict:
        body = {"name": clean_name(name)} if str(name or "").strip() else {}
        url = f"{GDRIVE}/{check_id(file_id)}/copy?" + urlencode({"fields": ITEM_FIELDS})
        return drive_file(self._call("POST", url, body))

    def star(self, file_id: str, starred: bool) -> dict:
        return self._patch(file_id, {"starred": bool(starred)})

    def trash(self, file_id: str) -> dict:
        return self._patch(file_id, {"trashed": True})

    def restore(self, file_id: str) -> dict:
        return self._patch(file_id, {"trashed": False})

    def delete_forever(self, file_id: str) -> None:
        self._call("DELETE", self._file_url(file_id))

    def empty_trash(self) -> None:
        self._call("DELETE", f"{GDRIVE}/trash")

    # ---- upload (the file arrives in base64 chunks)
    def upload(self, p: dict) -> dict:
        """One chunk of an upload: {uploadId, index, total, data, name, mime, parent}. The last chunk to arrive creates the file."""
        uid, index, total = p.get("uploadId"), p.get("index"), p.get("total")
        if not isinstance(uid, str) or not _UPLOAD_ID.match(uid):
            raise MailError("That upload isn't valid")
        if not (isinstance(index, int) and isinstance(total, int) and 0 < total <= 40 and 0 <= index < total):
            raise MailError("That upload isn't valid")
        name = clean_name(p.get("name"), "file name")
        mime = str(p.get("mime") or "")
        mime = mime if _MIME.match(mime) else "application/octet-stream"
        parent = "" if p.get("parent") in (None, "", "root") else check_id(p.get("parent"))
        chunk = self._decode(p.get("data"))
        self._expire()
        state = self._uploads.get(uid)
        if state is None:
            if len(self._uploads) >= MAX_PENDING:
                self._uploads.pop(next(iter(self._uploads)))
            state = self._uploads[uid] = {"parts": {}, "bytes": 0, "total": total, "at": self._clock()}
        if state["total"] != total:
            self._uploads.pop(uid, None)
            raise MailError("That upload isn't valid")
        if index not in state["parts"]:
            state["bytes"] += len(chunk)
        if state["bytes"] > MAX_UPLOAD:
            self._uploads.pop(uid, None)
            raise MailError(f"That file is over the {MAX_UPLOAD // 1048576} MB upload limit. Add it in Drive on the web instead.")
        state["parts"][index] = chunk
        if len(state["parts"]) < total:
            return {"done": False, "received": len(state["parts"])}
        data = b"".join(state["parts"][i] for i in range(total))
        self._uploads.pop(uid, None)
        return {"done": True, "file": self._send(name, mime, parent, data)}

    @staticmethod
    def _decode(data) -> bytes:
        try:
            chunk = base64.b64decode(str(data or ""), validate=True)
        except (binascii.Error, ValueError):
            raise MailError("That upload isn't valid") from None
        if not chunk or len(chunk) > MAX_CHUNK:
            raise MailError("That upload isn't valid")
        return chunk

    def _expire(self) -> None:
        cutoff = self._clock() - UPLOAD_TTL
        for key in [k for k, v in self._uploads.items() if v["at"] < cutoff]:
            self._uploads.pop(key)

    def _send(self, name: str, mime: str, parent: str, data: bytes) -> dict:
        meta = {"name": name, **({"parents": [parent]} if parent else {})}
        boundary = "nova" + secrets.token_hex(16)
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() \
            + data + f"\r\n--{boundary}--".encode()
        url = f"{GUPLOAD}?" + urlencode({"uploadType": "multipart", "fields": ITEM_FIELDS})
        return drive_file(self._call("POST", url, headers={"Content-Type": f"multipart/related; boundary={boundary}"}, raw=body, idempotent=False))

    # ---- sharing
    def permissions(self, file_id: str) -> dict:
        data = self._call("GET", f"{GDRIVE}/{check_id(file_id)}/permissions?" + urlencode(
            {"fields": "permissions(id,type,role,emailAddress,displayName)", "supportsAllDrives": "true"}))
        rows = [permission_row(p) for p in data.get("permissions", [])]
        link = next((r for r in rows if r["type"] == "anyone"), None)
        meta = self._call("GET", self._file_url(file_id, fields="webViewLink"))
        return {"people": [r for r in rows if r["type"] in ("user", "group")], "general": "anyone" if link else "restricted",
                "generalRole": link["role"] if link else "reader", "link": meta.get("webViewLink", "")}

    def share(self, file_id: str, email: str, role: str = "reader", notify: bool = True, message: str = "") -> dict:
        email, role = str(email or "").strip(), role if role in ROLES else "reader"
        if not _EMAIL.match(email):
            raise MailError("That doesn't look like an email address")
        params = {"sendNotificationEmail": "true" if notify else "false", "supportsAllDrives": "true"}
        if notify and str(message or "").strip():
            params["emailMessage"] = str(message).strip()[:500]
        url = f"{GDRIVE}/{check_id(file_id)}/permissions?" + urlencode(params)
        return permission_row(self._call("POST", url, {"type": "user", "role": role, "emailAddress": email}))

    def set_role(self, file_id: str, permission_id: str, role: str) -> dict:
        if role not in ROLES:
            raise MailError("Choose viewer, commenter or editor")
        url = f"{GDRIVE}/{check_id(file_id)}/permissions/{check_id(permission_id)}?supportsAllDrives=true"
        return permission_row(self._call("PATCH", url, {"role": role}))

    def unshare(self, file_id: str, permission_id: str) -> None:
        self._call("DELETE", f"{GDRIVE}/{check_id(file_id)}/permissions/{check_id(permission_id)}?supportsAllDrives=true")

    def set_access(self, file_id: str, access: str, role: str = "reader") -> dict:
        """General access: 'anyone' (with the link, as viewer/commenter/editor) or 'restricted'."""
        if access not in ("anyone", "restricted"):
            raise MailError("Choose restricted or anyone with the link")
        role = role if role in ROLES else "reader"
        existing = self._call("GET", f"{GDRIVE}/{check_id(file_id)}/permissions?" + urlencode({"fields": "permissions(id,type)", "supportsAllDrives": "true"}))
        anyone = next((p["id"] for p in existing.get("permissions", []) if p.get("type") == "anyone"), "")
        if access == "restricted":
            if anyone:
                self.unshare(file_id, anyone)
        elif anyone:
            self.set_role(file_id, anyone, role)
        else:
            self._call("POST", f"{GDRIVE}/{check_id(file_id)}/permissions?supportsAllDrives=true", {"type": "anyone", "role": role})
        return {"general": access, "generalRole": role if access == "anyone" else "reader"}
