{
  # Sona Community: programs made by people in Sona's community, like
  # Arch's AUR. Each program is one small file in programs/, which says
  # where its source is (an exact commit and its hash) and how to build it.
  # build.nix turns those files into packages; there is no other code here.
  #
  #   nix build .#NAME          build one program
  #   nix profile add github:chasecichorz/sona-community/REV#NAME
  #                             install it for yourself (Sona Manager does this)
  description = "Sona Community: programs from Sona's community, each built from its own pinned source";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAll (pkgs: import ./build.nix {
        inherit pkgs;
        programs = ./programs;
        takedowns = ./takedowns.json;
      });
    };
}
