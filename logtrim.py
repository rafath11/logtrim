#!/usr/bin/env python3
"""logtrim - summarize a big log file: counts by error pattern, top offenders,
level breakdown, and time range. Pure stdlib, no dependencies.

Usage:
    python3 logtrim.py app.log
    python3 logtrim.py app.log --top 20
    cat app.log | python3 logtrim.py -

Exit code: 0 if no ERROR/FATAL lines, 1 if any, 2 on usage/IO error.
"""
import argparse
import re
import sys
from collections import Counter
from datetime import datetime, timezone

LEVELS = ["FATAL", "CRITICAL", "ERROR", "WARN", "WARNING", "INFO", "DEBUG", "TRACE"]
LEVEL_RE = re.compile(r"\b(" + "|".join(LEVELS) + r")\b")
TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
HEX_RE = re.compile(r"\b(?:0x[0-9a-fA-F]+|[0-9a-fA-F]{16,})\b")
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
MAX_PATTERN_LEN = 160


def normalize(line):
    """Collapse variable parts of a line so similar messages group together."""
    s = TIMESTAMP_RE.sub("TS", line)
    s = UUID_RE.sub("UUID", s)
    s = HEX_RE.sub("HEX", s)
    s = IP_RE.sub("IP", s)
    s = NUMBER_RE.sub("N", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def display_pattern(pattern):
    """Cap a pattern for terminal output without affecting grouping."""
    if len(pattern) <= MAX_PATTERN_LEN:
        return pattern
    return pattern[:MAX_PATTERN_LEN - 3] + "..."


def timestamp_key(timestamp):
    """Convert a recognized ISO timestamp to a comparable UTC value."""
    value = timestamp
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    compact_offset = re.search(r"[+-]\d{4}$", value)
    if compact_offset:
        offset = compact_offset.group(0)
        value = value[:-5] + offset[:3] + ":" + offset[3:]
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    except (ValueError, OverflowError):
        return None


def main(argv=None):
    p = argparse.ArgumentParser(prog="logtrim", description="Summarize a log file by error pattern.")
    p.add_argument("file", help="log file to read, or '-' for stdin")
    p.add_argument("--top", type=int, default=10, help="how many top patterns to show (default 10)")
    args = p.parse_args(argv)
    if args.top < 1:
        p.error("--top must be at least 1")

    if args.file == "-":
        stream = sys.stdin
        close = False
    else:
        try:
            stream = open(args.file, "r", encoding="utf-8", errors="replace")
        except OSError as e:
            print("logtrim: cannot open %s: %s" % (args.file, e), file=sys.stderr)
            return 2
        close = True

    patterns = Counter()
    levels = Counter()
    total = 0
    first_ts = None
    first_key = None
    last_ts = None
    last_key = None

    try:
        for raw in stream:
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            total += 1
            m = TIMESTAMP_RE.search(line)
            if m:
                ts = m.group(0)
                key = timestamp_key(ts)
                if key is not None and (first_key is None or key < first_key):
                    first_ts = ts
                    first_key = key
                if key is not None and (last_key is None or key > last_key):
                    last_ts = ts
                    last_key = key
            lm = LEVEL_RE.search(line)
            level = lm.group(1) if lm else "NONE"
            if level == "WARNING":
                level = "WARN"
            if level == "CRITICAL":
                level = "FATAL"
            levels[level] += 1
            if level in ("ERROR", "FATAL"):
                patterns[normalize(line)] += 1
    except OSError as e:
        print("logtrim: read error: %s" % e, file=sys.stderr)
        return 2
    finally:
        if close:
            stream.close()

    print("Lines: %d" % total)
    if first_ts:
        print("Time range: %s -> %s" % (first_ts, last_ts))
    print("\nBy level:")
    for lvl in LEVELS + ["NONE"]:
        if levels.get(lvl):
            print(f"{lvl:<9} {levels[lvl]}")

    err = levels.get("ERROR", 0) + levels.get("FATAL", 0)
    print(f"\nTop error patterns ({min(args.top, len(patterns))} of {len(patterns)} distinct, {err} error lines):")
    if not patterns:
        print("  (none)")
    for pat, n in patterns.most_common(args.top):
        print(f"{n:>6}  {display_pattern(pat)}")

    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
