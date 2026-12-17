"""Locked queue with explicit recovery of abandoned claims."""
import argparse
import fcntl
import json
from pathlib import Path

from common import trials


def operate(path, action, preset="smoke", line=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        claimed = path.with_suffix(".claimed")
        done = path.with_suffix(".done")
        def read(file):
            return file.read_text().splitlines() if file.exists() else []
        def append(file, value):
            with file.open("a") as stream:
                stream.write(value + "\n")
        if action != "init" and not path.is_file():
            raise FileNotFoundError(f"Queue has not been initialized: {path}")
        if action == "init":
            lines = [json.dumps(t, sort_keys=True) for t in trials(preset)]
            if path.exists() and read(path) != lines:
                raise ValueError("Existing queue differs from preset")
            if not path.exists():
                path.write_text("\n".join(lines) + "\n")
        elif action == "claim":
            taken = set(read(claimed)) | set(read(done))
            for item in read(path):
                if item not in taken:
                    append(claimed, item)
                    return item
        elif action == "done":
            if line not in read(claimed):
                raise ValueError("Trial was not claimed")
            if line not in read(done):
                append(done, line)
        elif action == "resume":
            # Only invoke with all workers stopped.
            claimed.write_text("")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "claim", "done", "resume"])
    parser.add_argument("queue", type=Path)
    parser.add_argument("line", nargs="?")
    parser.add_argument("--preset", choices=["smoke", "full"], default="smoke")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        entries = list(trials(args.preset))
        for entry in entries:
            print(json.dumps(entry))
        print(f"{len(entries)} trials; estimated {len(entries)*280/3600:.2f} hours (planning + execution)")
        return
    result = operate(args.queue, args.action, args.preset, args.line)
    if result:
        print(result)


if __name__ == "__main__":
    main()
