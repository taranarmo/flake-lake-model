{
  description = "FLake - Fresh-water Lake Model (Fortran core and CLI driver)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };

        version = "1.0.0";

        # Source without local build trees, nix result links and model outputs
        # (matters for `path:` flakes / non-git checkouts).
        src = pkgs.lib.cleanSourceWith {
          src = pkgs.lib.cleanSource ./.;
          filter = path: type:
            let b = baseNameOf path; in
            !(type == "directory" && pkgs.lib.hasPrefix "build" b)
            && !(pkgs.lib.hasPrefix "result" b)
            && !(pkgs.lib.hasSuffix ".rslt" b);
        };

        flakePackage = pkgs.stdenv.mkDerivation {
          pname = "flake-lake-model";
          inherit version;
          inherit src;

          nativeBuildInputs = [ pkgs.gfortran pkgs.cmake ];
          # Python enables the reference-comparison tests in ctest.
          nativeCheckInputs = [ pkgs.python3 ];

          doCheck = true;
        };

        # Debug build with runtime checks (bounds, FP traps, sNaN init) + ctest.
        flakePackageDebug = flakePackage.overrideAttrs (old: {
          pname = "flake-lake-model-debug";
          cmakeBuildType = "Debug";
          cmakeFlags = (old.cmakeFlags or [ ]) ++ [ "-DFLAKE_ENABLE_CHECKS=ON" ];
          dontStrip = true;
        });

        # Shared by the tarball image and the streamed image.
        imageArgs = {
          name = "flake";
          tag = "latest";
          contents = [
            flakePackage
            pkgs.busybox
          ];
          config = {
            Entrypoint = [ "${flakePackage}/bin/flake" ];
            WorkingDir = "/workspace";
            Volumes = {
              "/workspace" = {};
            };
            Env = [
              "PATH=${flakePackage}/bin:${pkgs.busybox}/bin"
            ];
            Labels = {
              "org.opencontainers.image.title" = "FLake Lake Model";
              "org.opencontainers.image.description" = "1D Fresh-water Lake Model Fortran CLI Runtime";
              "org.opencontainers.image.url" = "https://github.com/taranarmo/flake-lake-model";
              "org.opencontainers.image.source" = "https://github.com/taranarmo/flake-lake-model";
              "org.opencontainers.image.vendor" = "FLake Community";
              "org.opencontainers.image.licenses" = "MIT";
              "org.opencontainers.image.version" = version;
            };
          };
          extraCommands = ''
            mkdir -p -m 1777 tmp
            mkdir -p -m 0777 workspace
            mkdir -p opt/flake
            cp -r ${./examples} opt/flake/examples
            chmod -R ugo+rX opt/flake/examples
          '';
        };

        dockerImage = pkgs.dockerTools.buildLayeredImage imageArgs;
        dockerStream = pkgs.dockerTools.streamLayeredImage imageArgs;
      in {
        packages.default = flakePackage;
        packages.model = flakePackage;
        packages.docker = dockerImage;
        packages.dockerStream = dockerStream;

        # `nix flake check` builds both variants and runs ctest in each.
        checks.default = flakePackage;
        checks.debug = flakePackageDebug;

        apps.default = {
          type = "app";
          program = "${flakePackage}/bin/flake";
        };
        apps.dockerStream = {
          type = "app";
          program = "${dockerStream}";
        };

        packages.wasm = pkgs.stdenv.mkDerivation {
          pname = "flake-wasm";
          inherit version;
          inherit src;

          nativeBuildInputs = [
            pkgs.lfortran
            pkgs.llvmPackages.llvm
            pkgs.llvmPackages.lld
            pkgs.nodejs
          ];

          buildPhase = ''
            patchShebangs test/
            ./test/build_and_test_wasm.sh
          '';

          installPhase = ''
            mkdir -p $out/bin
            cp build_wasm/flake.wasm $out/bin/
          '';
        };

        devShells.default = pkgs.mkShell {
          packages = with pkgs; [
            gfortran
            cmake
            ninja
            gnumake
            lfortran
            llvmPackages.llvm
            llvmPackages.lld
            nodejs
            python3
          ];
          # lfortran's setup hook exports FC=lfortran, which would make a plain
          # `cmake -B build` pick lfortran for the native build. The WASM script
          # calls lfortran explicitly, so default FC to gfortran here.
          shellHook = ''
            export FC=gfortran
          '';
        };
      }
    );
}
