"""Command line entry point. Without arguments it launches the GUI."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import __version__
from .config import Settings, data_dir
from .images import human_size
from .storage import IMAGE, TEXT, Store


def _store(args) -> Store:
    return Store(Path(args.home) if args.home else data_dir())


def cmd_gui(args) -> int:
    from .app import ClipVaultApp
    return ClipVaultApp(Path(args.home) if args.home else None).run()


def cmd_list(args) -> int:
    store = _store(args)
    kind = {"text": TEXT, "image": IMAGE}.get(args.kind or "")
    entries = store.search(query=args.query or "", kind=kind,
                           pinned_only=args.pinned, limit=args.limit)
    if not entries:
        print("(empty)")
        return 0
    for entry in entries:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.used_at))
        marker = "*" if entry.pinned else " "
        body = f"[{entry.width}x{entry.height}] {entry.image_name}" if entry.is_image else entry.preview
        print(f"{marker}{entry.id:>6}  {when}  {entry.kind:<5}  {body[:100]}")
    return 0


def cmd_stats(args) -> int:
    store = _store(args)
    stats = store.stats()
    print(f"entries : {stats['total']} ({stats['texts']} text, {stats['images']} image)")
    print(f"pinned  : {stats['pinned']}")
    print(f"database: {human_size(stats['db_bytes'])}")
    print(f"images  : {human_size(stats['image_bytes'])}")
    if stats["oldest"]:
        print("oldest  : " + time.strftime("%Y-%m-%d", time.localtime(stats["oldest"])))
    print(f"folder  : {store.dir}")
    print(f"search  : {'FTS5' if store.fts_enabled else 'LIKE fallback'}")
    return 0


def cmd_export(args) -> int:
    store = _store(args)
    count = store.export_json(Path(args.output))
    print(f"exported {count} entries -> {args.output}")
    return 0


def cmd_purge(args) -> int:
    store = _store(args)
    if args.all:
        removed = store.clear(keep_pinned=not args.include_pinned)
    else:
        settings = Settings.load(store.dir)
        removed = store.prune(args.max_entries or settings.max_entries,
                              args.days or settings.retention_days)
    print(f"removed {removed} entries")
    return 0


def cmd_startup(args) -> int:
    from . import startup
    if args.action == "enable":
        command = startup.enable()
        print(f"enabled: {command}" if command else "Windows only")
    elif args.action == "disable":
        print("disabled" if startup.disable() else "nothing to remove")
    else:
        print("enabled" if startup.is_enabled() else "disabled")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clipvault", description="Permanent clipboard history")
    parser.add_argument("--version", action="version", version=f"ClipVault {__version__}")
    parser.add_argument("--home", help="data folder (defaults to %%APPDATA%%\\ClipVault)")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("gui", help="launch the window and the tray icon (default)")

    listing = subparsers.add_parser("list", help="print the history")
    listing.add_argument("query", nargs="?", help="optional search text")
    listing.add_argument("--kind", choices=["text", "image"])
    listing.add_argument("--pinned", action="store_true")
    listing.add_argument("--limit", type=int, default=50)

    subparsers.add_parser("stats", help="show counts and disk usage")

    export = subparsers.add_parser("export", help="dump the history to JSON")
    export.add_argument("output")

    purge = subparsers.add_parser("purge", help="apply retention rules or wipe the history")
    purge.add_argument("--all", action="store_true", help="delete everything, not just old entries")
    purge.add_argument("--include-pinned", action="store_true")
    purge.add_argument("--max-entries", type=int)
    purge.add_argument("--days", type=int)

    autostart = subparsers.add_parser("startup", help="start ClipVault with Windows")
    autostart.add_argument("action", choices=["enable", "disable", "status"], nargs="?",
                           default="status")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    handlers = {
        None: cmd_gui, "gui": cmd_gui, "list": cmd_list, "stats": cmd_stats,
        "export": cmd_export, "purge": cmd_purge, "startup": cmd_startup,
    }
    return handlers[args.command](args)
