{
  description = "Simple self-hosted url shortener";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    git-hooks.url = "github:cachix/git-hooks.nix";
    pyproject-nix.url = "github:pyproject-nix/pyproject.nix";

    uv2nix = {
      url = "github:pyproject-nix/uv2nix";
      inputs.pyproject-nix.follows = "pyproject-nix";
    };

    pyproject-build-systems = {
      url = "github:pyproject-nix/build-system-pkgs";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.uv2nix.follows = "uv2nix";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      git-hooks,
      pyproject-nix,
      uv2nix,
      pyproject-build-systems,
      ...
    }:
    let
      inherit (nixpkgs) lib;
      forAllSystems = lib.genAttrs lib.systems.flakeExposed;

      workspace = uv2nix.lib.workspace.loadWorkspace { workspaceRoot = ./.; };

      overlay = workspace.mkPyprojectOverlay {
        sourcePreference = "wheel";
      };

      editableOverlay = workspace.mkEditablePyprojectOverlay {
        root = "$REPO_ROOT";
      };

      pythonSets = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          python = pkgs.python312;
        in
        (pkgs.callPackage pyproject-nix.build.packages {
          inherit python;
        }).overrideScope
          (
            lib.composeManyExtensions [
              pyproject-build-systems.overlays.wheel
              overlay
            ]
          )
      );

      check =
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          pythonSet = pythonSets.${system};
          testEnv = pythonSet.mkVirtualEnv "test-env" workspace.deps.all;

          pythonTest = pkgs.writeShellApplication {
            name = "python-test";
            runtimeInputs = [
              testEnv
            ];
            text = ''
              export PYTHONDONTWRITEBYTECODE=1
              export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"

              python -m pytest -q -p no:cacheprovider
            '';
          };
        in
        git-hooks.lib.${system}.run {
          src = ./.;

          hooks = {
            python-test = {
              enable = true;
              name = "python-test";
              entry = "${pythonTest}/bin/python-test";
              pass_filenames = false;
              stages = [ "pre-commit" ];
              verbose = true;
              files = "\\.(py|toml|nix)$|^uv\\.lock$";
              excludes = [
                "^\\.git/"
                "^\\.venv/"
                "^\\.pgdata/"
                "^\\.pytest_cache/"
                "__pycache__/"
                "^result"
              ];
            };
          };
        };
    in
    {
      checks = forAllSystems (system: {
        pre-commit-check = check system;
      });

      packages = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          pythonSet = pythonSets.${system};
          inherit (pkgs.callPackages pyproject-nix.build.util { }) mkApplication;

          app = mkApplication {
            venv = pythonSet.mkVirtualEnv "env" workspace.deps.default;
            package = pythonSet.link;
          };
        in
        {
          default = app;
          link = app;
        }
      );

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.default}/bin/link";
        };
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          pythonSet = pythonSets.${system}.overrideScope editableOverlay;
          virtualenv = pythonSet.mkVirtualEnv "dev-env" workspace.deps.all;
          preCommitCheck = check system;
        in
        {
          default = pkgs.mkShell {
            packages = [
              virtualenv
              pkgs.uv
              pkgs.postgresql
              pkgs.lazygit
            ];
            env = {
              UV_NO_SYNC = "1";
              UV_PYTHON = pythonSet.python.interpreter;
              UV_PYTHON_DOWNLOADS = "never";
            };
            shellHook = ''
              unset PYTHONPATH
              export REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
              export HTTPS_ONLY=false
              ${preCommitCheck.shellHook}
            '';
          };
        }
      );

      nixosModules.default =
        {
          config,
          lib,
          pkgs,
          ...
        }:
        let
          cfg = config.services.link;
          linkPkg = self.packages.${pkgs.system}.default;
          postgresEnv = lib.optionalAttrs cfg.postgres.enable {
            DATABASE_URL = "postgresql+asyncpg://${cfg.postgres.databaseUser}@/${cfg.postgres.databaseName}?host=/run/postgresql";
          };
        in
        {
          options.services.link = {
            enable = lib.mkEnableOption "Simple self-hosted url shortener";

            domain = lib.mkOption {
              type = lib.types.str;
              example = "example.com";
              description = "Public domain without https://";
            };

            adminUsername = lib.mkOption {
              type = lib.types.str;
              default = "admin";
              description = "Admin username for the web interface";
            };

            environmentFile = lib.mkOption {
              type = lib.types.path;
              default = "/etc/link/env";
              description = "Env-file with SECRET_KEY and ADMIN_PASSWORD_HASH (and DATABASE_URL if postgres.enable = false)";
            };

            port = lib.mkOption {
              type = lib.types.port;
              default = 8000;
              description = "Local port the HTTP server listens on";
            };

            apiPrefix = lib.mkOption {
              type = lib.types.str;
              default = "/api";
              description = "URL prefix for API routes";
            };

            httpsOnly = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Only accept Bearer tokens over HTTPS and mark session cookies as Secure";
            };

            proxyHeaders = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Trust X-Forwarded-* headers from the reverse proxy";
            };

            forwardedAllowIps = lib.mkOption {
              type = lib.types.str;
              default = "127.0.0.1";
              description = "Trusted proxy IPs/CIDRs for X-Forwarded-* headers, comma-separated";
            };

            loginMaxAttempts = lib.mkOption {
              type = lib.types.int;
              default = 10;
              description = "Maximum failed admin/token auth attempts before temporary blocking";
            };

            loginWindowSeconds = lib.mkOption {
              type = lib.types.int;
              default = 900;
              description = "Time window in seconds for counting failed auth attempts";
            };

            serviceUser = lib.mkOption {
              type = lib.types.str;
              default = "link";
              description = "System user that runs the service";
            };

            enableCaddy = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Enable the built-in Caddy reverse proxy and open ports 80 and 443";
            };

            postgres = {
              enable = lib.mkOption {
                type = lib.types.bool;
                default = true;
                description = "Enable the built-in PostgreSQL service";
              };

              databaseName = lib.mkOption {
                type = lib.types.str;
                default = "link";
                description = "PostgreSQL database name";
              };

              databaseUser = lib.mkOption {
                type = lib.types.str;
                default = "link";
                description = "PostgreSQL database user";
              };
            };
          };

          config = lib.mkIf cfg.enable {
            users.users.${cfg.serviceUser} = {
              isSystemUser = true;
              group = cfg.serviceUser;
              home = "/var/lib/${cfg.serviceUser}";
              createHome = true;
            };

            users.groups.${cfg.serviceUser} = { };

            services.postgresql = lib.mkIf cfg.postgres.enable {
              enable = true;
              ensureDatabases = [ cfg.postgres.databaseName ];
              ensureUsers = [
                {
                  name = cfg.postgres.databaseUser;
                  ensureDBOwnership = true;
                }
              ];
              settings = {
                shared_buffers = "256MB";
                work_mem = "8MB";
                max_connections = "50";
              };
            };

            systemd.services.link-migrate = {
              description = "link database migrations";
              after = lib.optionals cfg.postgres.enable [ "postgresql.service" ];
              wants = lib.optionals cfg.postgres.enable [ "postgresql.service" ];
              before = [ "link.service" ];
              wantedBy = [ "multi-user.target" ];

              environment = postgresEnv;

              serviceConfig = {
                Type = "oneshot";
                RemainAfterExit = true;
                User = cfg.serviceUser;
                Group = cfg.serviceUser;
                StateDirectory = cfg.serviceUser;
                WorkingDirectory = "/var/lib/${cfg.serviceUser}";
                EnvironmentFile = cfg.environmentFile;
                ExecStart = "${linkPkg}/bin/link migrate";
                ProtectSystem = "strict";
                NoNewPrivileges = true;
                PrivateTmp = true;
              };
            };

            systemd.services.link = {
              description = "simple self-hosted url shortener";
              after = [ "link-migrate.service" ] ++ lib.optionals cfg.postgres.enable [ "postgresql.service" ];
              wants = [ "link-migrate.service" ] ++ lib.optionals cfg.postgres.enable [ "postgresql.service" ];
              wantedBy = [ "multi-user.target" ];

              environment = {
                BASE_URL = "https://${cfg.domain}";
                PORT = toString cfg.port;
                API_PREFIX = cfg.apiPrefix;
                HTTPS_ONLY = lib.boolToString cfg.httpsOnly;
                PROXY_HEADERS = lib.boolToString cfg.proxyHeaders;
                FORWARDED_ALLOW_IPS = cfg.forwardedAllowIps;
                LOGIN_MAX_ATTEMPTS = toString cfg.loginMaxAttempts;
                LOGIN_WINDOW_SECONDS = toString cfg.loginWindowSeconds;
                ADMIN_USERNAME = cfg.adminUsername;
              }
              // postgresEnv;

              serviceConfig = {
                Type = "simple";
                User = cfg.serviceUser;
                Group = cfg.serviceUser;
                StateDirectory = cfg.serviceUser;
                WorkingDirectory = "/var/lib/${cfg.serviceUser}";
                EnvironmentFile = cfg.environmentFile;

                ExecStart = "${linkPkg}/bin/link serve";

                Restart = "on-failure";
                RestartSec = 3;
                ProtectSystem = "strict";
                NoNewPrivileges = true;
                PrivateTmp = true;
              };
            };

            services.caddy = lib.mkIf cfg.enableCaddy {
              enable = true;
              virtualHosts.${cfg.domain}.extraConfig = ''
                reverse_proxy 127.0.0.1:${toString cfg.port}
              '';
            };

            networking.firewall.allowedTCPPorts = lib.mkIf cfg.enableCaddy [
              80
              443
            ];
          };
        };
    };
}
