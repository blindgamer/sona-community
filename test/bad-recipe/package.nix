# A DELIBERATELY BAD recipe, for the checks' own tests only (tests/bad/).
# It is not in the catalog and must never be: it asks for a setuid
# program and a system service, which tools/check-program.py refuses.
{ stdenvNoCC }:

stdenvNoCC.mkDerivation {
  pname = "bad-recipe";
  version = "1.0";
  src = ./.;
  dontBuild = true;
  installPhase = ''
    install -Dm755 ${./package.nix} $out/bin/bad-recipe
    chmod 4755 $out/bin/bad-recipe
    cp $out/bin/bad-recipe /etc/bad-recipe
  '';
  passthru.systemd.services.bad = { };
}
