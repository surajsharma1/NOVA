"""People Nova can message. A plain file you edit: ~/.local/share/nova/contacts.txt, one person per line:

    Tarun = tarun@yourcompany.com             # Teams uses the work e-mail address
    Albin Xavier Varghese, Albin = albin@yourcompany.com

Everything before "=" is a name (comma-separated aliases allowed); matching tolerates speech-recognition slips ("Taran" finds "Tarun")."""
import os
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

MIN_NAME_MATCH = 0.75
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
TEMPLATE = """# People Nova can message on Teams. One per line:  Name, alias = work e-mail address
# Tarun = tarun@yourcompany.com
# Albin Xavier Varghese, Albin = albin@yourcompany.com
"""


@dataclass(frozen=True)
class Contact:
    name: str
    email: str


def contacts_file() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "contacts.txt"


def valid_email(value: str) -> bool:
    return bool(_EMAIL.fullmatch(value)) and len(value) <= 254


def create_template(path: Path | None = None) -> Path:
    """Create the contacts file with an example (never overwrites yours)."""
    path = path or contacts_file()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(TEMPLATE)
    return path


class Contacts:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else contacts_file()

    def _load(self) -> list:
        """[(alias, Contact)] — reread on every lookup so editing the file needs no restart."""
        try:
            lines = self._path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            line = line.split("#")[0].strip()
            if "=" not in line:
                continue
            names, _, email = line.partition("=")
            email = email.strip()
            aliases = [n.strip() for n in names.split(",") if n.strip()]
            if aliases and valid_email(email):
                contact = Contact(aliases[0], email)
                out.extend((a.lower(), contact) for a in aliases)
        return out

    def names(self) -> list:
        """Every name and alias in the file (for the speech recogniser's vocabulary)."""
        return list(dict.fromkeys(alias.title() for alias, _ in self._load()))

    def find(self, spoken: str):
        """The Contact `spoken` most plausibly names, or None (also when two different people match equally well)."""
        spoken = re.sub(r"[^a-z0-9' ]", "", spoken.lower()).strip()
        if not spoken:
            return None
        scored = {}
        for alias, contact in self._load():
            score = 1.0 if alias == spoken else SequenceMatcher(None, spoken, alias).ratio()
            if spoken in alias.split():                    # "Albin" for "Albin Xavier Varghese"
                score = max(score, .95)
            scored[contact] = max(score, scored.get(contact, 0.0))
        ranked = sorted(scored.items(), key=lambda kv: -kv[1])
        if not ranked or ranked[0][1] < MIN_NAME_MATCH:
            return None
        if len(ranked) > 1 and ranked[1][1] >= ranked[0][1] - 0.02:          # a tie between two people: never guess who gets a message
            return None
        return ranked[0][0]
