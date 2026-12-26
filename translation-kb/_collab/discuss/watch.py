"""Poll the discussion head. Never execute fetched code or change a working tree."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
BASE = "translation-kb/_collab/discuss/"
CARD = BASE + "HANDOFF.md"
ROLES = ("CODEX", "ANTIGRAVITY", "OPUS")
STOPS = {"CONSENSUS", "OWNER_REVIEW", "PAUSED"}
REF = "refs/kb-discuss/growth-01"
HASH = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def git(*args):
    proc = subprocess.run(["git", *args], cwd=ROOT, timeout=25,
                          env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never"),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode:
        raise OSError("git " + args[0] + " failed")
    return proc.stdout.decode("utf-8").strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate keys")
    return result


def parse(text):
    block = re.search(r"(?ms)^" + chr(96)*3 + r"json\s*\n(.*?)^" + chr(96)*3, text)
    require(block, "missing card")
    card = json.loads(block[1], object_pairs_hook=unique)
    n = card["TURN"]
    state = card["STATUS"]
    require(card["SESSION"] == "GROWTH-01" and card["PROTOCOL"] == "1.0", "session/version")
    require(type(n) is int and n > 0, "bad turn")
    require(state in STOPS | {"ACTIVE", "RATIFYING"}, "unknown status")
    require(card["LAST_REPORT"] == f"round/{n:02}-report.md", "bad path")
    require(card["LAST_SPEAKER"] == ROLES[(n-1) % 3], "wrong speaker")
    require(card["BALL_OWNER"] == ("OWNER" if state in STOPS else ROLES[n % 3]), "wrong owner")
    if state in {"CONSENSUS", "OWNER_REVIEW"}:
        require(card["LAST_SPEAKER"] == "CODEX", "invalid close")
    if state in {"RATIFYING", "CONSENSUS", "OWNER_REVIEW"}:
        require(isinstance(card["CANDIDATE"], str) and card["CANDIDATE"].strip(), "candidate required")
    return card


def validate(head):
    changes = git("log", "--first-parent", "--format=%H", head, "--", CARD).splitlines()
    require(changes, "no remote handoff")
    last, prev = None, None
    for n, commit in enumerate(reversed(changes), 1):
        card = parse(git("show", commit + ":" + CARD))
        require(card["TURN"] == n and card["PREVIOUS"] == prev, "broken handoff chain")
        if last:
            require(last["BALL_OWNER"] == card["LAST_SPEAKER"], "unauthorized transition")
        path = BASE + card["LAST_REPORT"]
        report = git("show", commit + ":" + path)
        for field, value in (("SESSION", card["SESSION"]), ("SPEAKER", card["LAST_SPEAKER"]),
                             ("REPLY_TO", f"{n-1:02}"), ("NEXT", card["BALL_OWNER"])):
            require(f"{field}: {value}" in [s.strip() for s in report.splitlines()], "invalid " + field)
        require(git("rev-parse", commit + ":" + path) == git("rev-parse", head + ":" + path),
                "historical report changed")
        prev = git("rev-parse", commit + ":" + CARD)
        last = card
    return dict(card, HEAD=head, CARD_BLOB=prev)


def poll(previous):
    remote = git("ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0]
    require(HASH.fullmatch(remote), "invalid SHA")
    if previous and remote == previous["HEAD"]:
        return previous
    git("fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
        "origin", "refs/heads/main:" + REF)
    head = git("rev-parse", REF)
    if previous:
        git("merge-base", "--is-ancestor", previous["HEAD"], head)
        if git("rev-parse", head + ":" + CARD) == previous["CARD_BLOB"]:
            require(not git("diff", "--name-only", previous["HEAD"], head, "--", BASE),
                    "discussion changed without handoff")
            return dict(previous, HEAD=head)
    return validate(head)


def emit(data):
    print(json.dumps(dict(data, CHECKED_UTC=datetime.now(timezone.utc).isoformat())), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--follow", action="store_true")
    parser.add_argument("--state", type=Path, help="optional local status outside repository")
    args = parser.parse_args()
    if args.state:
        if args.state.resolve().is_relative_to(ROOT) or not args.state.parent.is_dir():
            parser.error("state requires an existing external directory")
    previous, errors = None, 0
    while True:
        started = time.monotonic()
        delay = 10
        try:
            card = poll(previous)
        except (OSError, subprocess.TimeoutExpired):
            errors += 1
            delay = min(300, 10 * 2**min(errors-1, 5))
            row = dict(EVENT="RETRY", SECONDS=delay)
        except (ValueError, IndexError, KeyError, TypeError) as exc:
            emit(dict(EVENT="INVALID", REASON=type(exc).__name__))
            return 3
        else:
            errors = 0
            event = "STOP" if card["STATUS"] in STOPS else (
                "YOUR_TURN" if card["BALL_OWNER"] == args.role else "WAIT")
            row = dict(card, EVENT=event)
        if args.state:
            temp = args.state.with_name(args.state.name + "." + str(os.getpid()) + ".tmp")
            temp.write_text(json.dumps(dict(row, PID=os.getpid(), CHECKED=time.time())), encoding="utf-8")
            os.replace(temp, args.state)
        if errors:
            if errors == 1 or args.once:
                emit(row)
            if args.once:
                return 3
        else:
            if not previous or previous["CARD_BLOB"] != card["CARD_BLOB"]:
                emit(row)
            previous = card
            if event == "STOP":
                return 2
            if not args.follow and (event == "YOUR_TURN" or args.once):
                return 0 if event == "YOUR_TURN" else 1
        time.sleep(max(0, delay - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
