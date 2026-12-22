# build.nix: turns each programs/NAME.json into a package.
#
# A program file says where the source is (a GitHub repository, an exact
# commit and the hash of what that commit holds) and how to build it, in
# one of three ways ("recipe" "kind"):
#
#   flake        the program's own flake.nix; its packages.SYSTEM.PACKAGE
#                is used, and nothing else from it
#   package.nix  a package.nix in the program's repository, called with
#                this catalog's nixpkgs (pkgs.callPackage)
#   builder      no Nix in the program's repository: a standard nixpkgs
#                builder with a few settings from the file (python, make,
#                meson, cmake, go, rust, or script for plain files)
#
# tools/check-program.py checks every file before it comes in. What is
# checked again here, so that a file that slipped through can't do more:
# the source is fetched only by its exact commit and hash; the license
# must be free; and a program in takedowns.json can't be built at all.
{ pkgs, programs, takedowns }:

let
  lib = pkgs.lib;
  system = pkgs.stdenv.hostPlatform.system;

  takenDown = map (t: t.name) (builtins.fromJSON (builtins.readFile takedowns)).takedowns;

  files = lib.filterAttrs (n: t: t == "regular" && lib.hasSuffix ".json" n)
    (builtins.readDir programs);

  # A name of a nixpkgs package, like "ffmpeg" or "python3Packages.pyte".
  package = name:
    if builtins.match "[A-Za-z0-9_+-]+(\\.[A-Za-z0-9_+-]+)*" name == null
    then throw "Not a package name: ${name}"
    else lib.getAttrFromPath (lib.splitString "." name) pkgs;
  packages = names: map package names;

  # A path inside the source: relative, no "..", plain characters.
  inside = path:
    if builtins.match "[A-Za-z0-9_.+/-]+" path == null
      || lib.hasPrefix "/" path
      || builtins.elem ".." (lib.splitString "/" path)
    then throw "Not a plain path inside the source: ${path}"
    else path;

  build = file:
    let
      p = builtins.fromJSON (builtins.readFile (programs + "/${file}"));
      s = p.source;
      r = p.recipe;
      name = lib.removeSuffix ".json" file;
      src = builtins.fetchTree {
        type = "github";
        inherit (s) owner repo rev;
        narHash = s.hash;
      };
      root = if s ? dir then "${src}/${inside s.dir}" else "${src}";
      license = lib.getLicenseFromSpdxId p.license;
      version = r.version or "0-unstable-${builtins.substring 0 7 s.rev}";
      inputs = {
        buildInputs = packages (r.buildInputs or [ ]);
        nativeBuildInputs = packages (r.nativeBuildInputs or [ ]);
      };
      meta = {
        description = p.about;
        homepage = p.homepage;
        inherit license;
      } // lib.optionalAttrs (r ? mainProgram) { inherit (r) mainProgram; };
      common = inputs // { pname = name; inherit version; src = root; inherit meta; };

      builders = {
        python = pkgs.python3Packages.buildPythonApplication (common // {
          pyproject = true;
          build-system = map (n: pkgs.python3Packages.${n}) (r.buildSystem or [ "setuptools" ]);
          dependencies = map (n: pkgs.python3Packages.${n}) (r.pythonDependencies or [ ]);
        });
        make = pkgs.stdenv.mkDerivation (common // {
          makeFlags = [ "PREFIX=$(out)" ];
        });
        meson = pkgs.stdenv.mkDerivation (common // {
          nativeBuildInputs = [ pkgs.meson pkgs.ninja pkgs.pkg-config ] ++ inputs.nativeBuildInputs;
        });
        cmake = pkgs.stdenv.mkDerivation (common // {
          nativeBuildInputs = [ pkgs.cmake pkgs.pkg-config ] ++ inputs.nativeBuildInputs;
        });
        go = pkgs.buildGoModule (common // {
          vendorHash = r.vendorHash or null;
        });
        rust = pkgs.rustPlatform.buildRustPackage (common // {
          cargoHash = r.cargoHash;
        });
        # Plain files copied into place: "install" is {"bin/NAME": "FILE"},
        # and "runtimeInputs" are put on the PATH of what is in bin.
        script = pkgs.stdenv.mkDerivation (common // {
          nativeBuildInputs = [ pkgs.makeWrapper ] ++ inputs.nativeBuildInputs;
          dontBuild = true;
          installPhase = ''
            runHook preInstall
            ${lib.concatStrings (lib.mapAttrsToList (to: from: ''
              install -Dm${if lib.hasPrefix "bin/" to then "755" else "644"} \
                ${lib.escapeShellArg (inside from)} "$out"/${lib.escapeShellArg (inside to)}
            '') r.install)}
            runHook postInstall
          '';
          postFixup = lib.optionalString (r ? runtimeInputs) ''
            for f in "$out"/bin/*; do
              wrapProgram "$f" --prefix PATH : ${lib.escapeShellArg (lib.makeBinPath (packages r.runtimeInputs))}
            done
          '';
        });
      };

      flakeRef = "github:${s.owner}/${s.repo}/${s.rev}?narHash=${lib.escapeURL s.hash}"
        + lib.optionalString (s ? dir) "&dir=${inside s.dir}";

      made =
        if r.kind == "flake" then
          lib.addMetaAttrs meta (builtins.getFlake flakeRef).packages.${system}.${r.package or "default"}
        else if r.kind == "package.nix" then
          lib.addMetaAttrs meta (pkgs.callPackage "${root}/${inside (r.file or "package.nix")}" { })
        else if r.kind == "builder" then
          builders.${r.builder} or (throw "${name}: unknown builder ${r.builder}")
        else throw "${name}: unknown recipe kind ${r.kind}";
    in
    if p.name != name then throw "${file}: the name inside is ${p.name}"
    else if builtins.elem name takenDown then
      throw "${name} was taken down from Sona Community (takedowns.json)"
    else if !(license.free or false) then
      throw "${name}: the license ${p.license} is not a free license"
    else made;
in
lib.mapAttrs' (file: _: lib.nameValuePair (lib.removeSuffix ".json" file) (build file)) files
