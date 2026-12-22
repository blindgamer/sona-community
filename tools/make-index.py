#!/usr/bin/env python3
"""make-index.py: writes index.json, the list Sona Manager reads.

    python3 tools/make-index.py REV

REV is the catalog commit the list describes (git rev-parse HEAD): Sona
Manager installs a program from exactly that commit of this catalog. The
list has what Sona Manager shows (name, about, author, homepage, license)
and the program's own commit, so that it can offer an update when that
changes. Programs in takedowns.json are left out. GitHub runs this after
every merge (.github/workflows/merge.yml and index.yml).
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    if len(argv) != 1 or not re.match(r"^[0-9a-f]{40}$", argv[0]):
        print(__doc__)
        return 2
    with open(os.path.join(HERE, "takedowns.json")) as f:
        down = {t["name"] for t in json.load(f)["takedowns"]}
    programs = []
    folder = os.path.join(HERE, "programs")
    for n in sorted(os.listdir(folder)):
        if not n.endswith(".json"):
            continue
        with open(os.path.join(folder, n)) as f:
            p = json.load(f)
        if p["name"] in down:
            continue
        s = p["source"]
        programs.append({
            "name": p["name"], "about": p["about"], "author": p["author"],
            "homepage": p["homepage"], "license": p["license"],
            "source": f"https://github.com/{s['owner']}/{s['repo']}",
            "rev": s["rev"],
            # Moved into Sona's own catalog: Sona Manager prefers that one.
            **{k: p[k] for k in ("promoted_to", "team_id") if k in p},
        })
    index = {"format": 1, "catalogRev": argv[0], "programs": programs}
    with open(os.path.join(HERE, "index.json"), "w") as f:
        json.dump(index, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"index.json lists {len(programs)} program{'s' if len(programs) != 1 else ''}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
