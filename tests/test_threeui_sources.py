"""The ThreeUI sources must stay byte-identical to the published revisions (hashes from threeui.com/source-code/*.json)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import threeui_sources as T


def test_html_sources_match_published_hashes():
    for name, want in T.EXPECTED.items():
        assert T.sha((T.ROOT / "sources" / name).read_text()) == want, name


def test_generated_modules_are_in_sync_with_the_html():
    for name in T.EXPECTED:
        ts = (T.ROOT / (name.removesuffix(".html") + ".ts")).read_text()
        assert ts == T.module_text(name, (T.ROOT / "sources" / name).read_text()), f"{name}: run tools/threeui_sources.py"


def test_authored_pages_make_no_network_calls():
    for name in ("sign-up-button.html", "get-started-button.html"):
        html = (T.ROOT / "sources" / name).read_text()
        assert "fetch(" not in html and "XMLHttpRequest" not in html and "WebSocket" not in html


def test_components_only_change_the_host_boundary():
    for f in ("SignUpButton", "GetStartedButton", "LiquidMetalButton"):
        src = (ROOT / "web" / "components" / "threeui" / f"{f}.tsx").read_text()
        assert 'sandbox="allow-scripts"' in src and "allow-same-origin" not in src      # the iframes stay fully sandboxed


def test_background_components_are_verbatim_apart_from_marked_host_lines():
    import hashlib
    bgdir = ROOT / "web" / "components" / "threeui" / "bg"
    manifest = json.loads((bgdir / "manifest.json").read_text())
    assert len(manifest) >= 15
    for rel, want in manifest.items():
        lines = []
        for ln in (bgdir / rel).read_text().split("\n"):
            if "NOVA-HOST (was: " in ln:                       # a replaced import: restore the authored line
                ln = 'import generativeTreeSource from "./sources/generative-tree.html?raw";'
            elif ln.endswith("// NOVA-HOST"):
                continue
            lines.append(ln)
        assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == want, f"{rel} was edited"


def test_background_html_modules_match_their_sources():
    for bid, fn in (("generative-tree", "generative-tree.html"), ("flow-field", "flow-field.html")):
        html = (ROOT / "web/components/threeui/bg" / bid / "sources" / fn).read_text()
        assert (ROOT / "web/lib/threeui" / f"{bid}.ts").read_text().endswith(f"export default {json.dumps(html)};\n")


def test_character_filmstrip_source_is_published_revision():
    assert T.sha((T.ROOT / "sources" / "character-filmstrip.html").read_text()) == "4c98939e0e2b67efabcb8561c8b2e53b8c756e97bda44906b235ee7bc8f68b1c"
