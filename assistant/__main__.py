"""Try the assistant:  python -m assistant            (type commands, see what it would do)
                       python -m assistant --dry-run  (parse only, change nothing)
                       python -m assistant --listen   (say "Hey Nova ..." in the terminal)
                       python -m assistant --gui      (floating window; use ./start-assistant.sh)"""
import argparse
import sys

from assistant.actions import Actions, Result
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant.intents import parse


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="assistant")
    ap.add_argument("--dry-run", action="store_true", help="show the understood intent without running it")
    ap.add_argument("--gui", action="store_true", help="floating Nova window + always-listening voice (what start-assistant.sh runs)")
    ap.add_argument("--autostart", choices=("on", "off"), help="start NOVA (with Hey Nova listening) in the tray at every login")
    ap.add_argument("--contacts", action="store_true", help="create/show the file listing the people Nova can message")
    ap.add_argument("--grant-keyboard", action="store_true", help="one-time permission so Nova can type, press keys and click for you (shows a desktop dialog)")
    ap.add_argument("--test-pointer", action="store_true", help="move the mouse pointer to the middle and to two other spots (no clicks) to check it lands where it should")
    ap.add_argument("--listen", action="store_true", help="listen on the microphone for 'Hey Nova'")
    args = ap.parse_args(argv)
    if args.contacts:
        from assistant.contacts import create_template
        print(f"Edit this file — one person per line, e.g.  Tarun = tarun@yourcompany.com\n{create_template()}", file=sys.stderr)
        return 0
    if args.grant_keyboard:
        from core.remotekeys import KeyboardUnavailable, PortalKeyboard
        print("A dialog will ask whether NOVA may control the keyboard and mouse. Choose Allow.", file=sys.stderr)
        try:
            PortalKeyboard().grant()
        except KeyboardUnavailable as e:
            print(f"Not granted: {e}", file=sys.stderr)
            return 1
        print("Granted. Nova can now type, press keys and click when you ask.", file=sys.stderr)
        return 0
    if args.test_pointer:
        import time
        from assistant.screen import screen_info
        from core.remotekeys import KeyboardUnavailable, PortalKeyboard
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication([])
        w, h, screens = screen_info()
        if screens > 1:
            print("Pointer control is only set up for one screen so far: unplug the other monitor to test it.", file=sys.stderr)
            return 1
        print(f"Watch the mouse pointer: it will go to the middle, then 1/4 across and down, then 3/4 across and down ({w}x{h}).", file=sys.stderr)
        try:
            for fx, fy in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.75)):
                PortalKeyboard().move_pointer(fx * w, fy * h, w, h)
                time.sleep(1.5)
        except KeyboardUnavailable as e:
            print(f"Could not move the pointer: {e}", file=sys.stderr)
            return 1
        return 0
    if args.autostart:
        from pathlib import Path
        from core import autostart
        autostart.set_enabled(args.autostart == "on", str(Path(__file__).resolve().parent.parent / "start.sh"))
        print(f"NOVA {'will' if args.autostart == 'on' else 'will no longer'} start at login", file=sys.stderr)
        return 0
    if args.gui:
        from assistant.app import run_gui
        return run_gui([sys.argv[0]])
    index = AppIndex.scan()
    print(f"NOVA assistant ready — {len(index)} apps indexed. Ctrl+D to quit.", file=sys.stderr)
    if args.listen:
        from assistant.listener import run_listener
        from assistant.llm import default_answerer
        from assistant.brain import build_brain
        return run_listener(build_brain(default_answerer(), index))
    from assistant.llm import default_answerer
    from assistant.brain import build_brain
    brain = build_brain(default_answerer(), index)
    try:
        for line in sys.stdin if not sys.stdin.isatty() else iter(lambda: input("you> "), None):
            if not line.strip():
                continue
            if args.dry_run:
                i = parse(line)
                print(f"  {i.name} {dict(i.args)}")
            else:
                r: Result = brain.handle(line)
                print(f"  {'✓' if r.ok else '✗'} {r.say}")
    except (EOFError, KeyboardInterrupt):
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
