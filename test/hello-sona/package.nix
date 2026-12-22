# The test program of Sona Community's checks. It is not a real program
# and is not in the catalog: tests/good/hello-sona.json points at this
# folder, so the checks have something small and harmless to fetch and
# build. It prints one line, and has a menu entry.
{ stdenvNoCC }:

stdenvNoCC.mkDerivation {
  pname = "hello-sona";
  version = "1.0";
  src = ./.;
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    install -Dm755 hello-sona $out/bin/hello-sona
    install -Dm644 hello-sona.desktop $out/share/applications/hello-sona.desktop
    runHook postInstall
  '';
  meta.mainProgram = "hello-sona";
}
