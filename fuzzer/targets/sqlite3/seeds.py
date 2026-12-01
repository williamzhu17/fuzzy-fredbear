"""Write the SQLite seed corpus: a fixed sample of SQL test cases from SQLite's own fuzz corpus.

    python3 -I seeds.py <sqlite repo> <out dir>

The source is the xsql table of test/fuzzdata1.db ("SQL fuzz", about 9,900 SQL scripts) at one
fixed tag (SEED_TAG), so every SQLite version gets byte-identical seeds. The sample keeps the
cases of at most MAX_BYTES bytes, in sqlid order, and takes every k-th so that about N_SEEDS
remain. Each seed is written as-is: test/ossfuzz.c then runs it with its default selector byte.

OSS-Fuzz itself seeds with every test/*.test file, but those are Tcl scripts: sqlite3_exec()
stops at the first statement, which is almost always a Tcl line and a syntax error.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile

SEED_TAG = "version-3.53.0"
N_SEEDS = 300
MAX_BYTES = 4096


def main():
    repo, out = sys.argv[1], sys.argv[2]
    blob = subprocess.run(["git", "-C", repo, "show", f"{SEED_TAG}:test/fuzzdata1.db"],
                          capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "fuzzdata1.db")
        with open(path, "wb") as f:
            f.write(blob)
        db = sqlite3.connect(path)
        db.text_factory = bytes
        rows = [(i, bytes(s)) for i, s in db.execute("SELECT sqlid, sqltext FROM xsql ORDER BY sqlid")]
        db.close()
    rows = [(i, s) for i, s in rows if 3 <= len(s) <= MAX_BYTES]
    step = max(1, len(rows) // N_SEEDS)
    picked = rows[::step][:N_SEEDS]
    os.makedirs(out, exist_ok=True)
    for i, s in picked:
        with open(os.path.join(out, f"xsql-{i:05d}.sql"), "wb") as f:
            f.write(s)
    print(f"seeds.py: {len(picked)} seeds from {len(rows)} cases in {SEED_TAG}:test/fuzzdata1.db")


if __name__ == "__main__":
    main()
