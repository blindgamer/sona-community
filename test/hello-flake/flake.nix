{
  # The test program of Sona Community's checks, as a flake (tests/good/
  # hello-flake.json). Not a real program, and not in the catalog.
  description = "Sona Community's test program, as a flake";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
  outputs = { self, nixpkgs }: {
    packages.x86_64-linux.default =
      nixpkgs.legacyPackages.x86_64-linux.writeShellScriptBin "hello-sona-flake" ''
        echo "Hello from Sona Community's flake test program."
      '';
  };
}
