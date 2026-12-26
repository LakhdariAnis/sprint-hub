import argparse
import socket
import sys
from pathlib import Path

import uvicorn

from hubd import doctor, importer, init, install, phone_inbox, service, session
from hubd.api import HOST, PORT
from hubd.settings import load_current
from hubd.vault import vault_path


def port_busy() -> bool:
    with socket.socket() as probe:
        return probe.connect_ex((HOST, PORT)) == 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="hubd")
    commands = ["serve", "init", "import", "install-hook", "uninstall-hook"]
    commands += ["install-service", "uninstall-service", "doctor", "phone"]
    parser.add_argument("command", nargs="?", default="serve", choices=commands)
    parser.add_argument("project", nargs="?", help="import: only this project; phone: `pair`")
    parser.add_argument("--demo", action="store_true", help="run on built-in data, FakeRunner")
    parser.add_argument("--fix", action="store_true", help="doctor: write a missing .stignore")
    args = parser.parse_args()
    command = args.command
    if command == "phone":
        if args.project != "pair":
            parser.error("say `hubd phone pair`")
        sys.exit(phone_inbox.main())
    if args.project and command != "import":
        parser.error(f"{command} takes no project")
    if command == "init":
        sys.exit(init.main())
    if command in ("install-hook", "uninstall-hook"):  # in each account of hub.toml
        current = load_current(vault_path() / "hub.toml")
        if current.error:
            sys.exit(f"hubd: {current.error}")
        session.use(current.settings.folders(), Path.home())
    if command == "import":
        sys.exit(importer.main(args.project))
    if command == "install-hook":
        sys.exit(install.change_all(install.with_hook))
    if command == "doctor":
        sys.exit(doctor.main(fix=args.fix))
    if command == "install-service":
        sys.exit(service.install_service())
    if command == "uninstall-service":
        sys.exit(service.uninstall_service())
    if command == "uninstall-hook":
        sys.exit(install.change_all(install.uninstalled))
    if args.demo:
        print(f"hubd demo (built-in data, FakeRunner): http://{HOST}:{PORT}/", flush=True)
        app = "hubd.demo:demo_app"
    else:
        app = "hubd.api:serve_app"
    if port_busy():
        print(f"hubd: port {PORT} on {HOST} is already in use, not starting", file=sys.stderr)
        sys.exit(service.PORT_BUSY)  # the unit does not restart on this code
    # Open `/events` streams never close on their own: without a timeout, Ctrl+C waits forever.
    uvicorn.run(app, factory=True, host=HOST, port=PORT, timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
