#!/usr/bin/python3
"""NOVA screen-capture helper. Runs under the SYSTEM python3 (it has GStreamer + PipeWire); NOVA talks to it
over stdin/stdout JSON lines, so a capture problem can never freeze NOVA's own window.

Flow: xdg-desktop-portal ScreenCast (KDE shows its picker: a whole screen OR one window) -> PipeWire stream ->
GStreamer -> VP8/WebM file.  commands (stdin):  {"cmd":"start","out":PATH,"fps":30[,"remember":true,"token":T]}  {"cmd":"stop"}
events (stdout): portal | screen_token | recording | finished | error      Nothing is sent over any network.
With "remember" the portal is asked to remember the chosen screen (a restore token), so the next recording needs no picker.

Test modes (no desktop interaction):  --check               (exit 0 when every GStreamer piece recording needs is installed)
                                      --selftest SECONDS  (test pattern, full stdin/EOS path)
                                      --portal-probe       (CreateSession+SelectSources, then closes)"""
import json
import os
import re
import sys
import threading
import uuid

import gi

gi.require_version("Gst", "1.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

PORTAL, OBJ, SC = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.ScreenCast"
START_TIMEOUT = 120
TOKEN = re.compile(r"[A-Za-z0-9_.\-]{1,200}")   # what a portal restore token looks like; anything else is ignored


# the GStreamer elements the recording pipeline (pipeline_text) is built from
REQUIRED_ELEMENTS = ("pipewiresrc", "queue", "videorate", "videoconvert", "videoscale", "vp8enc", "webmmux", "filesink")


def emit(**kw):
    print(json.dumps(kw), flush=True)


class PortalError(Exception):
    pass


class Portal:
    """Minimal xdg-desktop-portal ScreenCast client (blocking calls; run it off the GLib main thread)."""

    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.sender = self.bus.get_unique_name()[1:].replace(".", "_")
        self.session, self.token = None, ""
        self.cancel = threading.Event()

    def _request(self, method, build_args, options, timeout):
        tok = "nova" + uuid.uuid4().hex[:12]
        options = {**options, "handle_token": GLib.Variant("s", tok)}
        path = f"{OBJ}/request/{self.sender}/{tok}"
        done, res = threading.Event(), {}

        def on_response(_c, _s, _p, _i, _sig, params):
            res["code"], res["results"] = params.unpack()
            done.set()
        sub = self.bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Request", "Response", path, None,
                                        Gio.DBusSignalFlags.NONE, on_response)  # subscribe BEFORE calling: no race
        try:
            fmt, args = build_args(options)
            self.bus.call_sync(PORTAL, OBJ, SC, method, GLib.Variant(fmt, args), GLib.VariantType("(o)"),
                               Gio.DBusCallFlags.NONE, -1, None)
            waited = 0.0
            while not done.wait(0.2):
                waited += 0.2
                if self.cancel.is_set():
                    raise PortalError("Cancelled")
                if waited > timeout:
                    raise PortalError("Timed out waiting for the screen picker")
        finally:
            self.bus.signal_unsubscribe(sub)
        if res["code"] == 1:
            raise PortalError("Screen sharing was cancelled")
        if res["code"] != 0:
            raise PortalError("The desktop refused screen sharing")
        return res["results"]

    def prepare(self, remember=False, token=""):
        """CreateSession + SelectSources (no dialog yet). `remember`: ask the desktop to remember the choice (persist until
        revoked); `token` is the choice remembered last time, which lets Start skip the picker."""
        r = self._request("CreateSession", lambda o: ("(a{sv})", (o,)),
                          {"session_handle_token": GLib.Variant("s", "nova" + uuid.uuid4().hex[:12])}, 30)
        self.session = r["session_handle"]
        modes = int(self.bus.call_sync(PORTAL, OBJ, "org.freedesktop.DBus.Properties", "Get",
                                       GLib.Variant("(ss)", (SC, "AvailableCursorModes")), GLib.VariantType("(v)"),
                                       Gio.DBusCallFlags.NONE, -1, None).unpack()[0])
        opts = {"types": GLib.Variant("u", 3),               # 1 = whole screen, 2 = one window: the picker offers both
                "multiple": GLib.Variant("b", False), "persist_mode": GLib.Variant("u", 2 if remember else 0)}   # 0 = ask every time
        if remember and token:
            opts["restore_token"] = GLib.Variant("s", token)
        if modes & 2:
            opts["cursor_mode"] = GLib.Variant("u", 2)       # draw the cursor into the video
        self._request("SelectSources", lambda o: ("(oa{sv})", (self.session, o)), opts, 30)

    def choose(self):
        """Start: KDE shows its picker. Returns (pipewire fd, node id, (w, h))."""
        r = self._request("Start", lambda o: ("(osa{sv})", (self.session, "", o)), {}, START_TIMEOUT)
        if not r.get("streams"):
            raise PortalError("Nothing was selected")
        self.token = str(r.get("restore_token") or "")
        node, props = r["streams"][0]
        size = props.get("size") or (1920, 1080)
        res, fds = self.bus.call_with_unix_fd_list_sync(
            PORTAL, OBJ, SC, "OpenPipeWireRemote", GLib.Variant("(oa{sv})", (self.session, {})), GLib.VariantType("(h)"),
            Gio.DBusCallFlags.NONE, -1, None, None)
        return fds.get(res.unpack()[0]), int(node), (int(size[0]), int(size[1]))

    def close(self):
        if self.session:
            try:
                self.bus.call_sync(PORTAL, self.session, "org.freedesktop.portal.Session", "Close", None, None,
                                   Gio.DBusCallFlags.NONE, 5000, None)
            except GLib.Error:
                pass
            self.session = None


def pipeline_text(source: str, size, fps: int, threads: int) -> str:
    w, h = (size[0] // 2 * 2, size[1] // 2 * 2)
    return (f"{source} ! queue max-size-buffers=3 max-size-bytes=0 max-size-time=0 leaky=downstream ! "
            f"videorate ! video/x-raw,framerate={fps}/1 ! videoconvert ! videoscale add-borders=true ! "
            f"video/x-raw,width={w},height={h},pixel-aspect-ratio=1/1 ! queue ! "
            f"vp8enc deadline=1 cpu-used=8 threads={threads} target-bitrate=4000000 keyframe-max-dist=90 ! "
            f"webmmux ! filesink name=sink")


class Capture:
    def __init__(self, loop):
        self.loop, self.portal, self.pipe, self.out, self.stopping = loop, None, None, "", False

    def start_portal(self, out, fps, remember=False, token=""):
        self.out = out
        threading.Thread(target=self._flow, args=(out, fps, remember, token), daemon=True, name="portal").start()

    def _flow(self, out, fps, remember, token):
        try:
            self.portal = Portal()
            emit(event="portal", message="Starting with your remembered screen…" if remember and token else "Waiting for you to pick a screen or window…")
            self.portal.prepare(remember, token)
            fd, node, size = self.portal.choose()
            if remember and TOKEN.fullmatch(self.portal.token):
                emit(event="screen_token", token=self.portal.token)
            GLib.idle_add(self.begin, f"pipewiresrc fd={fd} path={node} do-timestamp=true keepalive-time=1000 resend-last=true",
                          size, fps, out)
        except (PortalError, GLib.Error) as e:
            self.fail(str(e) if isinstance(e, PortalError) else "Could not reach the screen-sharing portal")

    def begin(self, source, size, fps, out):
        try:
            self.out = out
            self.pipe = Gst.parse_launch(pipeline_text(source, size, fps, min(4, os.cpu_count() or 2)))
            self.pipe.get_by_name("sink").set_property("location", out)  # path never goes through the parser
            bus = self.pipe.get_bus()
            bus.add_signal_watch()
            bus.connect("message", self._on_message)
            self.pipe.set_state(Gst.State.PLAYING)
            emit(event="recording", size=f"{size[0]}x{size[1]}")
        except GLib.Error as e:
            self.fail(f"Could not start the encoder: {e.message}")
        return False

    def _on_message(self, _bus, msg):
        if msg.type == Gst.MessageType.EOS:
            self.finish()
        elif msg.type == Gst.MessageType.ERROR:
            self.fail(f"Capture error: {msg.parse_error()[0].message}")

    def stop(self):
        if not self.portal and not self.pipe:
            return self._quit()                # nothing was ever started: just leave
        if self.portal and not self.pipe:
            self.portal.cancel.set()           # still waiting in the picker
            return
        if self.pipe and not self.stopping:
            self.stopping = True
            self.pipe.send_event(Gst.Event.new_eos())            # lets webmmux write duration + cues
            GLib.timeout_add_seconds(10, lambda: (self.finish(), False)[1])  # never hang if EOS is lost

    def finish(self):
        if self.pipe:
            self.pipe.set_state(Gst.State.NULL)
            self.pipe = None
            size = os.path.getsize(self.out) if os.path.exists(self.out) else 0
            emit(event="finished", path=self.out, bytes=size)
        self._quit()

    def fail(self, message):
        if self.pipe:
            self.pipe.set_state(Gst.State.NULL)
            self.pipe = None
        emit(event="error", message=message)
        self._quit()

    def _quit(self):
        if self.portal:
            self.portal.close()
        GLib.idle_add(self.loop.quit)


def read_commands(cap):
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("cmd") == "start" and isinstance(msg.get("out"), str):
            fps = msg.get("fps") if isinstance(msg.get("fps"), int) and 5 <= msg["fps"] <= 60 else 30
            remember = msg.get("remember") is True
            token = msg["token"] if isinstance(msg.get("token"), str) and TOKEN.fullmatch(msg["token"]) else ""
            GLib.idle_add(lambda o=msg["out"], f=fps, r=remember, t=token: (cap.start_portal(o, f, r, t), False)[1])
        elif msg.get("cmd") == "stop":
            GLib.idle_add(lambda: (cap.stop(), False)[1])
    GLib.idle_add(lambda: (cap.stop(), False)[1])               # NOVA went away: finish cleanly


def main(argv):
    Gst.init(None)
    if "--check" in argv:
        missing = [name for name in REQUIRED_ELEMENTS if Gst.ElementFactory.find(name) is None]
        print(json.dumps({"ok": not missing, "missing": missing}), flush=True)
        return 1 if missing else 0
    loop = GLib.MainLoop()
    if "--portal-probe" in argv:                      # replies are delivered by the main loop, so work off-thread
        def probe():
            try:
                p = Portal()
                p.prepare()
                print(json.dumps({"ok": True, "session": bool(p.session)}), flush=True)
                p.close()
            except (PortalError, GLib.Error) as e:
                print(json.dumps({"ok": False, "error": str(e)}), flush=True)
            GLib.idle_add(loop.quit)
        threading.Thread(target=probe, daemon=True).start()
        loop.run()
        return 0
    cap = Capture(loop)
    if "--selftest" in argv:
        secs = int(argv[argv.index("--selftest") + 1])
        out = argv[argv.index("--selftest") + 2]
        src = "videotestsrc is-live=true pattern=ball"
        GLib.idle_add(lambda: (cap.begin(src, (1280, 720), 30, out), False)[1])
        GLib.timeout_add_seconds(secs, lambda: (cap.stop(), False)[1])
    if "--selftest" not in argv:                      # (stdin EOF = NOVA went away = finish cleanly)
        threading.Thread(target=read_commands, args=(cap,), daemon=True).start()
    loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
