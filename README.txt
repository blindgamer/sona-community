Sona Community
==============

Sona Community is a catalog of programs made by people in Sona's
community, a little like Arch's AUR. Anyone can add their program.
People install them from Sona Manager, in the Community Programs
category, or with the "sona community" command. They are installed for
the one person who installs them, never for the whole computer.

Community programs are not checked by the Sona team. Automatic checks
make sure each one is free software, builds, and asks for nothing more
than a plain program, but nobody reads the program's code for you.
Install only what you trust.

This repository holds one small file per program, in the programs
folder, and the parts that check and build them. It holds no program
code: each file says where its program's code is.


Adding your program, the easy way
---------------------------------

On Sona: open Sona Manager, go to Community Programs, and press "Submit
a program". Type your program's name, one line about what it does, your
name, and the address of your program's public GitHub repository. Sona
Manager works out the rest, checks that it builds, and opens the pull
request for you. If you are not signed in to GitHub yet, it helps you
sign in first.

From a terminal: sona community submit https://github.com/YOU/PROGRAM

When the checks pass, the pull request is merged by itself, usually
within half an hour. Then everyone sees your program in Sona Manager.


What your program needs
-----------------------

- A public GitHub repository.
- A free license, in a file called LICENSE or COPYING (MIT, GPL, Apache,
  BSD, MPL and the like).
- A way for Nix to build it. One of:
  - a flake.nix with a package (and its flake.lock committed), or
  - a package.nix, written like a nixpkgs package (it is called with
    pkgs.callPackage), or
  - nothing at all, if it is a Python program with a pyproject.toml, or
    builds with make, meson or cmake, or is plain files (a script).
- For a menu entry, a .desktop file in share/applications.

It must be a plain program: no NixOS module, no system service, nothing
that runs as root (setuid), and nothing written outside its own package.
The build gets no internet, apart from Nix's standard downloads with a
known hash.


Adding your program by hand
---------------------------

Make one file, programs/NAME.json, where NAME is your program's name in
small letters, digits and dashes. For example, programs/hello-sona.json:

{
  "name": "hello-sona",
  "about": "Says hello, as an example",
  "author": "Your Name",
  "homepage": "https://github.com/YOU/hello-sona",
  "source": {
    "type": "github",
    "owner": "YOU",
    "repo": "hello-sona",
    "rev": "THE FULL COMMIT, 40 LETTERS AND DIGITS",
    "hash": "sha256-...="
  },
  "license": "MIT",
  "recipe": { "kind": "package.nix" }
}

The parts:

- name: the same as the file's name, without .json.
- about: one line, at most 150 characters.
- author: your name, or your project's.
- homepage: an address starting with https://.
- source: where the code is. rev is the exact commit: in your program's
  folder, git rev-parse HEAD prints it. It must be on your main branch
  or a tag. hash is printed by:
      nix flake prefetch github:YOU/hello-sona/REV
  If the program is in a folder of the repository, add "dir": "FOLDER".
- license: the SPDX name of the license, such as MIT, GPL-3.0-or-later,
  Apache-2.0 or MPL-2.0.
- recipe: how to build it. One of:
    { "kind": "flake", "package": "default" }
    { "kind": "package.nix", "file": "package.nix" }
    { "kind": "builder", "builder": "python" }
  Builders are python, make, meson, cmake, go, rust and script. They can
  also have: version, mainProgram, buildInputs and nativeBuildInputs
  (lists of nixpkgs package names), pythonDependencies and buildSystem
  (lists of python3Packages names), vendorHash (go), cargoHash (rust,
  needed), and for script: install, like
  { "bin/hello-sona": "hello-sona.sh" }, and runtimeInputs (nixpkgs
  programs it runs).

Then fork this repository, add the file, and open a pull request. One
pull request adds or changes exactly one file in programs, and nothing
else.


Checking it yourself first
--------------------------

In a copy of this repository, with Nix:

    python3 tools/check-program.py programs/NAME.json

It prints one line per check, "ok" or "PROBLEM", the same checks GitHub
runs. Add --offline for a quick look without fetching or building.


Updating your program
---------------------

Change rev and hash in your file to the new commit, in a pull request of
its own. It is checked and merged like a new one. People who installed
it are offered the update in Sona Manager; nothing is updated by itself.

A pull request can't change which repository an existing program comes
from. Ask a maintainer for that, in the pull request.


What the checks do
------------------

On every pull request, GitHub runs tools/check-program.py from this
repository's main branch (never from the pull request), with a token
that can only read. It checks that:

- the pull request adds or changes exactly one file in programs, and
  nothing else;
- the file is valid, with every part there and nothing else;
- the name was not taken down;
- rev is a full commit on the main branch or a tag of a public
  repository, and the code there has the stated hash;
- the license is free;
- the recipe asks for nothing dangerous (see "What your program needs");
- the program builds with Nix, and what it built holds no system parts
  (system services, D-Bus system services, polkit rules, udev rules,
  setuid programs).

When everything passed for the pull request's newest commit, another
workflow (merge.yml) merges it. It checks again, with GitHub, that only
one program file is changed, and never runs anything from the pull
request. Then index.json, the list Sona Manager reads, is written again.


For the maintainers
-------------------

The maintainers are chasecichorz (Chase), jhdrummer3 (Josh), kcrpine
(Kevin) and kc0usm-collab. Only they may change takedowns.json and
anything outside programs/.

- Taking a program down: add it to takedowns.json, with the date and a
  plain reason, and push to main:
    {"takedowns": [{"name": "NAME", "date": "2026-12-22",
                    "reason": "what was wrong"}]}
  It leaves the list at once, can't be installed or built any more, and
  Sona Manager tells everyone who has it, and offers to remove it. The
  name can't be used again. Contributors can't change takedowns.json:
  the checks refuse it, and CODEOWNERS names the maintainers.
- Promotion: a community program can move into Sona's own catalog,
  checked by the Sona team. A team reviewer opens the promotion pull
  request in Sona, using the community entry's pinned rev and hash, with
  "fromCommunity": "NAME" in Sona's entry. Here a maintainer adds
  "promoted_to": "team" to the program's file (and "team_id": "ID" when
  its id in Sona differs from its name). Sona Manager then prefers Sona's
  own one, and offers everyone who has the community copy to switch.
  Pull requests from contributors can't set these.
- Anything else (build.nix, the checks, removing a program, moving one
  to another repository) is done by a maintainer, by hand. Pull requests
  that change more than one program file are never merged by themselves.
- tests/run-tests.py tests the checks with good and bad files (tests/good
  and tests/bad). The programs in the test folder exist only for these
  tests and are never in the catalog. Run it after changing the checks:
      python3 tests/run-tests.py            (needs the internet and Nix)
      python3 tests/run-tests.py --offline
- The catalog builds with the nixpkgs in flake.lock, kept the same as
  Sona's, so programs share most of what they need with the system.


License
-------

The catalog itself (these files) is under the MIT license, in LICENSE.
Each program has its own license, named in its file.
