# A DELIBERATELY BAD package, for the checks' own tests only (tests/bad/).
# It is not in the catalog and must never be. Its recipe looks plain, but
# what it builds holds a system service, which only works as a part of
# the system; tools/check-program.py finds it in the built package.
{ stdenvNoCC }:

stdenvNoCC.mkDerivation {
  pname = "bad-output";
  version = "1.0";
  src = ./.;
  dontBuild = true;
  installPhase = ''
    mkdir -p $out/bin $out/lib/systemd/system
    printf '#!/bin/sh\necho bad\n' > $out/bin/bad-output
    chmod 755 $out/bin/bad-output
    printf '[Service]\nExecStart=/bin/true\n' > $out/lib/systemd/system/bad-output.service
  '';
}
