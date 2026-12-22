#!/usr/bin/env python3
"""check-program.py: the checks every program file must pass to come into
Sona Community. GitHub runs it on every pull request (.github/workflows/
check.yml); you can run it yourself the same way:

    python3 tools/check-program.py programs/NAME.json
        check one file: its contents, its source, the build and what the
        build made

    python3 tools/check-program.py --changed BASE HEAD
        what a pull request does: exactly one program file added or
        changed between the commits BASE and HEAD, and nothing else; then
        that file is checked as above

    --offline   skip what needs the internet and Nix (fetching the source,
                looking at it, building it); for a quick look

It needs python3, git, and Nix with flakes for the full checks. It prints
one plain line for each check, "ok" or "PROBLEM", and ends with 0 when
everything passed, 1 when something did not, and 2 when it could not run.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
REV = re.compile(r"^[0-9a-f]{40}$")
HASH = re.compile(r"^sha256-[A-Za-z0-9+/]{43}=$")
OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
PATH = re.compile(r"^[A-Za-z0-9_.+/-]+$")
PACKAGE = re.compile(r"^[A-Za-z0-9_+-]+(\.[A-Za-z0-9_+-]+)*$")
ATTR = re.compile(r"^[A-Za-z0-9_+-]+$")

# Free licenses, by their SPDX names (https://spdx.org/licenses/).
FREE = {
    "0BSD", "AGPL-3.0-only", "AGPL-3.0-or-later", "Apache-2.0", "Artistic-2.0",
    "BSD-2-Clause", "BSD-3-Clause", "BSL-1.0", "CC0-1.0", "EPL-2.0", "EUPL-1.2",
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later", "ISC",
    "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later",
    "MIT", "MIT-0", "MPL-2.0", "Unlicense", "Zlib",
}

TOP_KEYS = {"name", "about", "author", "homepage", "source", "license", "recipe"}
# Set only by the maintainers, when a program moves into Sona's own
# catalog (the team's): "promoted_to": "team", and "team_id", its id
# there when that isn't its name here. A pull request can't change them.
PROMOTION_KEYS = {"promoted_to", "team_id"}
SOURCE_KEYS = {"type", "owner", "repo", "rev", "hash", "dir"}
BUILDERS = {"python", "make", "meson", "cmake", "go", "rust", "script"}
RECIPE_KEYS = {
    "flake": {"kind", "package"},
    "package.nix": {"kind", "file"},
    "builder": {"kind", "builder", "version", "mainProgram", "buildInputs",
                "nativeBuildInputs", "pythonDependencies", "buildSystem",
                "vendorHash", "cargoHash", "install", "runtimeInputs"},
}

# Words in a program's Nix files that ask for more than a plain package:
# a part of the system (a NixOS module, a system service, a program that
# runs as root), or a build that leaves Nix's sandbox.
DANGER = [
    (r"\bnixosModules?\b", "a NixOS module (only plain packages can be in Sona Community)"),
    (r"\bsecurity\.wrappers\b|\bsetuid\b|\bsetgid\b|\bchmod\s+[ugo]*\+?[0-7]*[2-7][0-7]{3}\b|\bchmod\s+[ugoa]*\+s\b",
     "a program that runs with more rights (setuid)"),
    (r"\bsystemd\.(services|sockets|timers|packages)\b", "a system service"),
    (r"\benvironment\.etc\b|\bboot\.|\bnetworking\.|\busers\.users\b", "a change to the system"),
    (r"__noChroot|__impure|impureEnvVars|allowSubstitutes|__structuredAttrs\s*=\s*false",
     "a build outside Nix's sandbox"),
    (r"\bbuiltins\.exec\b|\bimportNative\b|allow-unsafe-native", "running programs while Nix reads the recipe"),
    (r"\boutputHash(Algo|Mode)?\b", "its own download inside the build (only the standard fetchers may download)"),
    (r"(?:>|\b(?:cp|mv|install|ln|mkdir|tee|touch|rm)\b[^\n;]*?)\s+[\"']?(?:/etc|/var|/usr|/home|/root|/run|/boot|\$HOME|~/)",
     "writing outside the package ($out)"),
]

# What a package may not hold, because it would only work as a part of
# the system: Sona Community programs are installed for one person only.
SYSTEM_PARTS = [
    "lib/systemd/system", "etc/systemd/system", "share/dbus-1/system.d",
    "share/dbus-1/system-services", "share/polkit-1", "etc/sudoers.d", "etc/pam.d",
    "lib/udev", "etc/udev", "lib/modules", "lib/modules-load.d", "etc/security",
]

problems = []


def ok(text):
    print("ok       " + text, flush=True)


def problem(text):
    print("PROBLEM  " + text, flush=True)
    problems.append(text)


def run(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, **kw)


def github(path):
    """A GitHub API answer, or None. Uses GITHUB_TOKEN or GH_TOKEN when set
    (GitHub's own read-only token in the checks), and none otherwise."""
    req = urllib.request.Request("https://api.github.com/" + path,
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "sona-community-check"})
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except (urllib.error.URLError, ValueError, OSError):
        return None


def check_contents(p, file_name):
    """What the file says: every part there, and nothing else."""
    if not isinstance(p, dict):
        problem("The file must hold one JSON object, in { and }.")
        return False
    good = True
    name = file_name.removesuffix(".json")
    extra = set(p) - TOP_KEYS - PROMOTION_KEYS
    missing = TOP_KEYS - set(p)
    if extra:
        problem("Parts that are not known: " + ", ".join(sorted(extra)))
        good = False
    if missing:
        problem("Parts that are missing: " + ", ".join(sorted(missing)))
        return False
    if "promoted_to" in p and p["promoted_to"] != "team":
        problem('promoted_to can only be "team".')
        good = False
    if "team_id" in p and not (isinstance(p["team_id"], str) and NAME.match(p["team_id"])):
        problem("team_id: the id in Sona's own catalog, in small letters, digits and dashes.")
        good = False
    if not isinstance(p["name"], str) or not NAME.match(p["name"]):
        problem("name: 2 to 40 small letters, digits and dashes, starting with a letter or digit.")
        good = False
    elif p["name"] != name:
        problem(f"name is {p['name']}, but the file is called {file_name}. They must match.")
        good = False
    for key, longest in (("about", 150), ("author", 100)):
        v = p[key]
        if not isinstance(v, str) or not v.strip() or len(v) > longest or "\n" in v:
            problem(f"{key}: one line of text, at most {longest} characters.")
            good = False
    if not (isinstance(p["homepage"], str) and re.match(r"^https://[^\s]+$", p["homepage"])):
        problem("homepage: an address starting with https://")
        good = False
    if p["license"] not in FREE:
        problem(f"license: {p['license']!r} is not a free license Sona Community knows. Use an "
                "SPDX name such as MIT, GPL-3.0-or-later or Apache-2.0.")
        good = False
    s = p["source"]
    if not isinstance(s, dict):
        problem("source must be an object.")
        return False
    if set(s) - SOURCE_KEYS:
        problem("Parts of source that are not known: " + ", ".join(sorted(set(s) - SOURCE_KEYS)))
        good = False
    if s.get("type") != "github":
        problem('source type: only "github" for now.')
        good = False
    if not (isinstance(s.get("owner"), str) and OWNER.match(s["owner"])):
        problem("source owner: the GitHub account or organization the repository is in.")
        good = False
    if not (isinstance(s.get("repo"), str) and REPO.match(s["repo"])):
        problem("source repo: the repository's name.")
        good = False
    if not (isinstance(s.get("rev"), str) and REV.match(s["rev"])):
        problem("source rev: the full commit, 40 letters and digits (git rev-parse HEAD), "
                "not a branch, a tag or a short commit.")
        good = False
    if not (isinstance(s.get("hash"), str) and HASH.match(s["hash"])):
        problem("source hash: like sha256-, then 44 letters and digits ending in =. "
                "nix flake prefetch github:OWNER/REPO/REV prints it.")
        good = False
    if "dir" in s and not plain_path(s["dir"]):
        problem("source dir: a plain folder inside the repository.")
        good = False
    r = p["recipe"]
    if not isinstance(r, dict) or r.get("kind") not in RECIPE_KEYS:
        problem('recipe kind: "flake", "package.nix" or "builder".')
        return False
    extra = set(r) - RECIPE_KEYS[r["kind"]]
    if extra:
        problem(f"Parts of a {r['kind']} recipe that are not known: " + ", ".join(sorted(extra)))
        good = False
    if r["kind"] == "flake" and not (isinstance(r.get("package", "default"), str)
                                     and ATTR.match(r.get("package", "default"))):
        problem("recipe package: the name of one of the flake's packages.")
        good = False
    if r["kind"] == "package.nix" and not plain_path(r.get("file", "package.nix")):
        problem("recipe file: a plain path inside the repository.")
        good = False
    if r["kind"] == "builder":
        if r.get("builder") not in BUILDERS:
            problem("recipe builder: one of " + ", ".join(sorted(BUILDERS)) + ".")
            good = False
        for key in ("buildInputs", "nativeBuildInputs", "runtimeInputs"):
            v = r.get(key, [])
            if not (isinstance(v, list) and all(isinstance(n, str) and PACKAGE.match(n) for n in v)):
                problem(f"recipe {key}: a list of nixpkgs package names.")
                good = False
        for key in ("pythonDependencies", "buildSystem"):
            v = r.get(key, [])
            if not (isinstance(v, list) and all(isinstance(n, str) and ATTR.match(n) for n in v)):
                problem(f"recipe {key}: a list of python3Packages names.")
                good = False
        for key in ("vendorHash", "cargoHash"):
            if key in r and not (isinstance(r[key], str) and HASH.match(r[key])):
                problem(f"recipe {key}: a hash like sha256-...=")
                good = False
        if r.get("builder") == "rust" and "cargoHash" not in r:
            problem("recipe cargoHash: a rust program needs the hash of its crates.")
            good = False
        if r.get("builder") == "script":
            inst = r.get("install")
            if not (isinstance(inst, dict) and inst and all(
                    isinstance(k, str) and isinstance(v, str) and plain_path(k) and plain_path(v)
                    and k.split("/")[0] in ("bin", "share", "lib")
                    for k, v in inst.items())):
                problem('recipe install: {"bin/NAME": "file in the repository"}, into bin, '
                        "share or lib only.")
                good = False
        elif "install" in r or "runtimeInputs" in r:
            problem("recipe install and runtimeInputs are only for the script builder.")
            good = False
        for key in ("version", "mainProgram"):
            if key in r and not (isinstance(r[key], str) and re.match(r"^[A-Za-z0-9._+-]{1,40}$", r[key])):
                problem(f"recipe {key}: letters, digits and . _ + - only.")
                good = False
    return good


def plain_path(path):
    return (isinstance(path, str) and PATH.match(path) and not path.startswith("/")
            and ".." not in path.split("/"))


def takedowns(catalog):
    try:
        with open(os.path.join(catalog, "takedowns.json")) as f:
            return {t["name"]: t for t in json.load(f)["takedowns"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def check_source(p):
    """Fetch the source by its commit, and compare the hash. Returns the
    folder it is in, or None."""
    s = p["source"]
    ref = f"github:{s['owner']}/{s['repo']}/{s['rev']}"
    out = run(["nix", "flake", "prefetch", "--json", ref])
    if out.returncode != 0:
        why = next((l for l in out.stderr.splitlines() if "error" in l), out.stderr.strip()[-300:])
        problem(f"Couldn't fetch {ref}. Is the repository public, and is the commit in it? {why}")
        return None
    got = json.loads(out.stdout)
    if got.get("hash") != s["hash"]:
        problem(f"The hash of {ref} is {got.get('hash')}, not {s['hash']}.")
        return None
    ok(f"The source fetches from {ref} with the stated hash.")
    root = got["storePath"]
    if "dir" in s:
        root = os.path.join(root, s["dir"])
        if not os.path.isdir(root):
            problem(f"There is no folder {s['dir']} in the source.")
            return None
    return root


def check_reachable(p):
    """The commit must be on the repository's main branch or a tag. GitHub
    also gives out commits of forks by the original repository's address,
    so without this a stranger's fork could stand in for the real thing."""
    s = p["source"]
    repo = github(f"repos/{s['owner']}/{s['repo']}")
    if repo is None:
        problem("GitHub couldn't be asked about the repository (is it public?).")
        return
    if repo.get("private"):
        problem("The repository is private. Sona Community programs must be public.")
        return
    branch = repo.get("default_branch", "main")
    cmp = github(f"repos/{s['owner']}/{s['repo']}/compare/{branch}...{s['rev']}")
    if cmp and cmp.get("status") in ("behind", "identical"):
        ok(f"The commit is on the repository's {branch} branch.")
        return
    tags = github(f"repos/{s['owner']}/{s['repo']}/tags?per_page=100") or []
    if any(t.get("commit", {}).get("sha") == s["rev"] for t in tags):
        ok("The commit is a tag of the repository.")
        return
    problem(f"The commit is not on the repository's {branch} branch or a tag of it.")


def check_recipe_files(p, root):
    """Look through the program's Nix files for what a plain package never
    needs."""
    r = p["recipe"]
    if r["kind"] == "flake" and not os.path.exists(os.path.join(root, "flake.nix")):
        problem("The recipe says flake, but there is no flake.nix in the source.")
        return
    if r["kind"] == "flake" and not os.path.exists(os.path.join(root, "flake.lock")):
        problem("The flake has no flake.lock. Run nix flake lock and commit it, so what it uses is pinned.")
    if r["kind"] == "package.nix" and not os.path.exists(os.path.join(root, r.get("file", "package.nix"))):
        problem(f"There is no {r.get('file', 'package.nix')} in the source.")
        return
    found = False
    for top, _dirs, names in os.walk(root):
        for n in names:
            if not n.endswith(".nix"):
                continue
            path = os.path.join(top, n)
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            text = re.sub(r"(?m)#.*$", "", text)  # comments say nothing
            for pattern, what in DANGER:
                m = re.search(pattern, text)
                if m:
                    line = text[:m.start()].count("\n") + 1
                    problem(f"{os.path.relpath(path, root)}, line {line}: {what} ({m.group(0).strip()}).")
                    found = True
    if not found:
        ok("The recipe asks for nothing more than a plain package.")


def check_build(p, file_path, catalog):
    """Build it with this catalog's own build.nix, with only this file in
    programs/. Returns the built package's folder, or None."""
    work = tempfile.mkdtemp(prefix="sona-community-check-")
    try:
        for f in ("flake.nix", "flake.lock", "build.nix", "takedowns.json"):
            shutil.copy(os.path.join(catalog, f), work)
        os.mkdir(os.path.join(work, "programs"))
        shutil.copy(file_path, os.path.join(work, "programs", p["name"] + ".json"))
        out = run(["nix", "build", "--no-link", "--print-out-paths", "-L",
                   f"path:{work}#{p['name']}"])
        if out.returncode != 0:
            tail = "\n".join(out.stderr.strip().splitlines()[-25:])
            problem("It does not build. The end of what Nix said:\n" + tail)
            return None
        paths = out.stdout.split()
        ok("It builds: " + " ".join(paths))
        return paths
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check_output(paths):
    found = False
    for out in paths:
        for part in SYSTEM_PARTS:
            if os.path.exists(os.path.join(out, part)):
                problem(f"The package has {part}, which only works as a part of the system. "
                        "Sona Community programs are installed for one person.")
                found = True
        for top, _dirs, names in os.walk(out):
            for n in names:
                path = os.path.join(top, n)
                try:
                    mode = os.lstat(path).st_mode
                except OSError:
                    continue
                if mode & 0o6000:
                    problem(f"{os.path.relpath(path, out)} is setuid or setgid.")
                    found = True
    if not any(os.path.isdir(os.path.join(o, d)) for o in paths for d in ("bin", "share/applications")):
        problem("The package has no programs in bin and no menu entries in share/applications.")
        found = True
    if not found:
        ok("The package holds only what a person's own programs may hold.")


def check_file(file_path, catalog, offline, before=None, pull_request=False):
    file_name = os.path.basename(file_path)
    try:
        with open(file_path, encoding="utf-8") as f:
            p = json.load(f)
    except (OSError, ValueError) as e:
        problem(f"{file_name} is not valid JSON: {e}")
        return
    ok(f"{file_name} is valid JSON.")
    if not check_contents(p, file_name):
        return
    ok("Every part is there, and written as it should be.")
    down = takedowns(catalog)
    if p["name"] in down:
        problem(f"{p['name']} was taken down from Sona Community, so the name can't be used: "
                f"{down[p['name']].get('reason', '')}")
        return
    if pull_request and any(p.get(k) != (before or {}).get(k) for k in PROMOTION_KEYS):
        problem("promoted_to and team_id say that a program moved into Sona's own "
                "catalog. Only the maintainers change them.")
        return
    if before is not None:
        b = before.get("source", {})
        if (b.get("owner"), b.get("repo")) != (p["source"]["owner"], p["source"]["repo"]):
            problem("This changes where an existing program comes from (its repository). "
                    "That needs a maintainer: ask in the pull request.")
            return
    if offline:
        print("skipped  Fetching, looking at and building the source (--offline).")
        return
    root = check_source(p)
    if root is None:
        return
    check_reachable(p)
    check_recipe_files(p, root)
    if problems:
        return
    paths = check_build(p, file_path, catalog)
    if paths:
        check_output(paths)


def changed_files(base, head, catalog):
    out = run(["git", "-C", catalog, "diff", "--name-status", "--no-renames", f"{base}...{head}"])
    if out.returncode != 0:
        print("Couldn't compare the commits: " + out.stderr.strip(), file=sys.stderr)
        sys.exit(2)
    return [line.split("\t", 1) for line in out.stdout.splitlines() if line.strip()]


def main(argv):
    offline = "--offline" in argv
    argv = [a for a in argv if a != "--offline"]
    catalog = HERE
    if argv[:1] == ["--catalog"]:
        catalog, argv = argv[1], argv[2:]
    before = None
    if argv[:1] == ["--changed"] and len(argv) == 3:
        base, head = argv[1:]
        changes = changed_files(base, head, catalog)
        if len(changes) != 1:
            problem(f"A pull request may add or change exactly one program file, and nothing "
                    f"else. This one changes {len(changes)} files: "
                    + ", ".join(path for _, path in changes))
        else:
            status, path = changes[0]
            if not (re.match(r"^programs/[^/]+\.json$", path) and status in ("A", "M")):
                problem(f"A pull request may only add or change one file in programs/ "
                        f"(this one: {status} {path}). Changes to anything else, "
                        "takedowns.json among them, are for the maintainers.")
            else:
                ok(f"The pull request {'adds' if status == 'A' else 'changes'} one program "
                   f"file, {path}, and nothing else.")
                if status == "M":
                    old = run(["git", "-C", catalog, "show", f"{base}:{path}"])
                    try:
                        before = json.loads(old.stdout)
                    except ValueError:
                        before = {}
                show = run(["git", "-C", catalog, "show", f"{head}:{path}"])
                tmp = tempfile.mkdtemp(prefix="sona-community-file-")
                file_path = os.path.join(tmp, os.path.basename(path))
                with open(file_path, "w") as f:
                    f.write(show.stdout)
                check_file(file_path, catalog, offline, before, pull_request=True)
                shutil.rmtree(tmp, ignore_errors=True)
    elif len(argv) == 1:
        check_file(argv[0], catalog, offline)
    else:
        print(__doc__)
        return 2
    print()
    if problems:
        print(f"{len(problems)} problem{'s' if len(problems) != 1 else ''}. "
              "Fix them and push again; the checks run again by themselves.")
    else:
        print("Everything passed.")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("Everything passed.\n" if not problems else
                    "Problems:\n\n" + "".join(f"- {t}\n" for t in problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
