#!/usr/bin/python3
"""sprint-hub in a small WebKit window: about a third of the RAM of a Chrome app window.

The system's Python, not uv's: it has `gi`. Needs python-gobject and webkit2gtk-4.1.
"""

import os
import sys
from urllib.parse import urlsplit

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2  # noqa: E402

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
HUB = urlsplit(URL).netloc


def decide(_view, decision, kind):
    """Links out of the hub open in the browser."""
    if kind == WebKit2.PolicyDecisionType.RESPONSE:
        return False
    uri = decision.get_navigation_action().get_request().get_uri()
    if urlsplit(uri).netloc == HUB or uri.startswith(("about:", "blob:", "data:")):
        return False
    decision.ignore()
    if uri.startswith(("http://", "https://", "mailto:")):
        Gio.AppInfo.launch_default_for_uri(uri, None)
    return True


def failed(view, *_):
    """hubd is down or restarts: try again until it is there."""
    GLib.timeout_add_seconds(2, lambda: view.load_uri(URL))
    return True


def close(*_):
    """The page may ask first, as it does in a browser; `close` comes back when it is over."""
    view.try_close()
    return True


GLib.set_prgname("sprint-hub-app")  # the window's class in Hyprland
home = os.path.join(GLib.get_user_data_dir(), "sprint-hub", "window")  # what the page remembers
cache = os.path.join(GLib.get_user_cache_dir(), "sprint-hub", "window")
data = WebKit2.WebsiteDataManager(base_data_directory=home, base_cache_directory=cache)
view = WebKit2.WebView(web_context=WebKit2.WebContext(website_data_manager=data))
view.connect("decide-policy", decide)
view.connect("load-failed", failed)
view.get_settings().set_javascript_can_access_clipboard(True)
window = Gtk.Window(title="sprint-hub", default_width=1400, default_height=900)
window.connect("delete-event", close)
view.connect("close", Gtk.main_quit)
window.add(view)
window.show_all()
view.load_uri(URL)
Gtk.main()
