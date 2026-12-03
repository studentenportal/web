{
  description = "python devshell";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    pre-commit-hooks = {
      url = "github:cachix/git-hooks.nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    treefmt-nix = {
      url = "github:numtide/treefmt-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      treefmt-nix,
      pre-commit-hooks,
      ...
    }:
    let
      systems = nixpkgs.lib.platforms.unix;
      eachSystem =
        f:
        nixpkgs.lib.genAttrs systems (
          system:
          f (
            import nixpkgs {
              inherit system;
              config = { };
              overlays = [ ];
            }
          )
        );
      treefmtPkg =
        pkgs:
        (treefmt-nix.lib.evalModule pkgs (_: {
          projectRootFile = "flake.nix";
          programs = {
            # python
            black.enable = true;
            # docker
            dockerfmt.enable = true;
            # yaml
            yamlfmt.enable = true;
            # toml
            taplo.enable = true;
            # markdown
            mdformat.enable = true;
            # nix
            nixfmt.enable = true;
            statix.enable = true;
          };
        })).config.build.wrapper;
    in
    {
      devShells = eachSystem (
        pkgs:
        let
          inherit (self.checks.${pkgs.stdenv.hostPlatform.system}) pre-commit-check;
        in
        {
          default = pkgs.mkShellNoCC {
            inherit (pre-commit-check) shellHook;
            buildInputs = pre-commit-check.enabledPackages;
            packages = [
              pkgs.black
              (pkgs.python3.withPackages (
                p: with p; [
                  django
                ]
              ))
            ];
          };
        }
      );

      formatter = eachSystem treefmtPkg;

      checks = eachSystem (pkgs: {
        pre-commit-check = pre-commit-hooks.lib.${pkgs.stdenv.hostPlatform.system}.run {
          src = ./.;
          hooks.treefmt = {
            enable = true;
            packageOverrides.treefmt = treefmtPkg pkgs;
          };
        };
      });
    };
}
