"""CLI: python -m bugs list | inject <id>|all | restore <id>|all"""
import sys

from .catalog import BUGS, BY_ID, inject, restore, restore_all, status


def main(argv):
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for b in BUGS:
            print(f"{b.id:<18} [{status(b):<8}] {b.description}")
    elif cmd == "inject" and len(argv) == 2:
        for b in (BUGS if argv[1] == "all" else [BY_ID[argv[1]]]):
            inject(b.id)
        print("injected", argv[1])
    elif cmd == "restore" and len(argv) == 2:
        restore_all() if argv[1] == "all" else restore(argv[1])
        print("restored", argv[1])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
