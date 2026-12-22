#!/usr/bin/env python3
"""run-tests.py: tests tools/check-program.py with good and bad files.

    python3 tests/run-tests.py            everything (needs the internet and Nix)
    python3 tests/run-tests.py --offline  only what needs neither

The good files (tests/good) must pass; each bad file (tests/bad) must be
refused, for the reason it was made for. Then pull requests are made in
a scratch copy of the catalog: one that adds a single program file must
pass, and ones that add two files, change takedowns.json, change a
program's repository, or use a name that was taken down must be refused.
The test programs are in test/; they are not in the catalog.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(HERE, "tools", "check-program.py")
OFFLINE = "--offline" in sys.argv

# file: (needs the internet, what the checker must say)
BAD = {
    "wrong-hash.json": (True, "The hash of"),
    "dangerous-recipe.json": (True, "setuid"),
    "system-service.json": (True, "lib/systemd/system"),
    "not-free.json": (False, "is not a free license"),
    "short-rev.json": (False, "the full commit"),
    "name-mismatch.json": (False, "They must match"),
    "unknown-part.json": (False, "Parts that are not known: postInstall"),
    "escaping-path.json": (False, "recipe install"),
    "no-such-commit.json": (True, "Couldn't fetch"),
}

failures = []


def result(what, good, detail=""):
    print(("ok    " if good else "FAIL  ") + what, flush=True)
    if not good:
        failures.append(what)
        if detail:
            print("      " + detail.replace("\n", "\n      "))


def check(*args, catalog=None):
    argv = [sys.executable, CHECK]
    if catalog:
        argv += ["--catalog", catalog]
    argv += list(args)
    if OFFLINE:
        argv.append("--offline")
    return subprocess.run(argv, capture_output=True, text=True)


for name in sorted(os.listdir(os.path.join(HERE, "tests", "good"))):
    out = check(os.path.join(HERE, "tests", "good", name))
    result(f"good file {name} passes", out.returncode == 0, out.stdout + out.stderr)

for name, (online, said) in sorted(BAD.items()):
    if online and OFFLINE:
        print(f"skip  bad file {name} (needs the internet)")
        continue
    out = check(os.path.join(HERE, "tests", "bad", name))
    result(f"bad file {name} is refused ({said})",
           out.returncode == 1 and said in out.stdout, out.stdout + out.stderr)


# Pull requests, in a scratch copy of the catalog.
def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout.strip()


scratch = tempfile.mkdtemp(prefix="sona-community-tests-")
try:
    repo = os.path.join(scratch, "catalog")
    os.mkdir(repo)
    for f in ("flake.nix", "flake.lock", "build.nix", "takedowns.json"):
        shutil.copy(os.path.join(HERE, f), repo)
    os.mkdir(os.path.join(repo, "programs"))
    shutil.copy(os.path.join(HERE, "tests", "good", "hello-sona.json"),
                os.path.join(repo, "programs", "hello-sona.json"))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")

    def pr(what, change, should_pass, said=""):
        git(repo, "checkout", "-q", "-B", "pr", base)
        change()
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", what)
        head = git(repo, "rev-parse", "HEAD")
        out = check("--changed", base, head, catalog=repo)
        good = (out.returncode == 0) if should_pass else (out.returncode == 1 and said in out.stdout)
        result(f"pull request that {what}: {'passes' if should_pass else 'refused'}", good,
               out.stdout + out.stderr)
        git(repo, "checkout", "-q", "main")

    def add(name, source="good/hello-sona-script.json", edit=None):
        def change():
            with open(os.path.join(HERE, "tests", source)) as f:
                p = json.load(f)
            p["name"] = name
            if edit:
                edit(p)
            with open(os.path.join(repo, "programs", name + ".json"), "w") as f:
                json.dump(p, f, indent=2)
        return change

    pr("adds one program file", add("hello-sona-script"), True)
    pr("adds two program files",
       lambda: (add("one-more")(), add("two-more")()), False, "exactly one program file")

    def also_takedowns():
        add("one-more")()
        with open(os.path.join(repo, "takedowns.json"), "w") as f:
            json.dump({"takedowns": [{"name": "hello-sona", "reason": "x"}]}, f)
    pr("adds a program and changes takedowns.json", also_takedowns, False, "exactly one program file")

    def only_takedowns():
        with open(os.path.join(repo, "takedowns.json"), "w") as f:
            json.dump({"takedowns": []}, f, indent=4)
    pr("changes only takedowns.json", only_takedowns, False, "are for the maintainers")

    def other_file():
        with open(os.path.join(repo, "build.nix"), "a") as f:
            f.write("\n")
    pr("changes build.nix", other_file, False, "are for the maintainers")

    def moved(p):
        p["source"]["owner"] = "somebody-else"
    pr("changes where an existing program comes from",
       add("hello-sona", "good/hello-sona.json", moved), False, "needs a maintainer")

    def promote(p):
        p["promoted_to"] = "team"
    pr("marks a program as promoted into Sona's own catalog",
       add("hello-sona", "good/hello-sona.json", promote), False, "Only the maintainers")

    def remove_one():
        os.remove(os.path.join(repo, "programs", "hello-sona.json"))
    pr("removes a program", remove_one, False, "are for the maintainers")

    # A name that was taken down can't be used again.
    with open(os.path.join(repo, "takedowns.json"), "w") as f:
        json.dump({"takedowns": [{"name": "taken", "reason": "it sent spam",
                                  "date": "2026-12-22"}]}, f)
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "takedown")
    base = git(repo, "rev-parse", "HEAD")
    pr("adds a program with a name that was taken down", add("taken"), False, "taken down")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print()
print("All tests passed." if not failures else f"{len(failures)} failed.")
sys.exit(1 if failures else 0)
