"""Bridge registrations for the Drive / Docs / Sheets engine methods (kept out of api.py)."""


def _g(drive, p, key: str = "provider"):
    """Only Google accounts support these; OneDrive keeps listing and download only."""
    from core.mail_oauth import MailError
    if p.get(key, "google") != "google":
        raise MailError("That is only available for Google Drive")
    return drive


def reg_drive_extras(reg, drive, _str) -> None:
    ops, docs, sheets = drive.ops, drive.docs, drive.sheets

    def g(fn):
        return lambda p: (_g(drive, p), fn(p))[1]

    reg("files.get", g(lambda p: ops.get(_str(p, "id"))))
    reg("files.create", g(lambda p: ops.create(_str(p, "type"), _str(p, "name"), _str(p, "parent", ""))))
    reg("files.upload", g(lambda p: ops.upload(p)))
    reg("files.rename", g(lambda p: ops.rename(_str(p, "id"), _str(p, "name"))))
    reg("files.move", g(lambda p: ops.move(_str(p, "id"), _str(p, "to", ""))))
    reg("files.copy", g(lambda p: ops.copy(_str(p, "id"), _str(p, "name", ""))))
    reg("files.star", g(lambda p: ops.star(_str(p, "id"), bool(p.get("starred", True)))))
    reg("files.trash", g(lambda p: ops.trash(_str(p, "id"))))
    reg("files.restore", g(lambda p: ops.restore(_str(p, "id"))))
    reg("files.deleteForever", g(lambda p: (ops.delete_forever(_str(p, "id")), {})[1]))
    reg("files.emptyTrash", g(lambda p: (ops.empty_trash(), {})[1]))
    reg("files.permissions", g(lambda p: ops.permissions(_str(p, "id"))))
    reg("files.share", g(lambda p: ops.share(_str(p, "id"), _str(p, "email"), _str(p, "role", "reader"), bool(p.get("notify", True)), _str(p, "message", ""))))
    reg("files.setRole", g(lambda p: ops.set_role(_str(p, "id"), _str(p, "permissionId"), _str(p, "role"))))
    reg("files.unshare", g(lambda p: (ops.unshare(_str(p, "id"), _str(p, "permissionId")), {})[1]))
    reg("files.setAccess", g(lambda p: ops.set_access(_str(p, "id"), _str(p, "access"), _str(p, "role", "reader"))))
    reg("files.export", g(lambda p: {"path": str(drive.export(_str(p, "id"), _str(p, "format"), _str(p, "tab", "")))}))
    reg("docs.create", lambda p: docs.create(_str(p, "name")))
    reg("docs.read", lambda p: docs.read(_str(p, "id")))
    reg("docs.edit", lambda p: docs.edit(_str(p, "id"), _str(p, "action"), p))
    reg("sheets.create", lambda p: sheets.create(_str(p, "name")))
    reg("sheets.meta", lambda p: sheets.meta(_str(p, "id")))
    reg("sheets.read", lambda p: sheets.read(_str(p, "id"), _str(p, "range"), bool(p.get("formulas", False))))
    reg("sheets.append", lambda p: (sheets.append(_str(p, "id"), _str(p, "range"), p.get("values")), {})[1])
    reg("sheets.addTab", lambda p: sheets.add_tab(_str(p, "id"), _str(p, "title")))
    reg("sheets.deleteTab", lambda p: (sheets.delete_tab(_str(p, "id"), p.get("tab")), {})[1])
    reg("sheets.renameTab", lambda p: (sheets.rename_tab(_str(p, "id"), p.get("tab"), _str(p, "title")), {})[1])
    reg("sheets.addDimension", lambda p: (sheets.add_dimension(_str(p, "id"), p.get("tab"), _str(p, "dimension"), p.get("count", 1)), {})[1])
