# minecraft-bootstrap

A small CLI used as a Kubernetes init-container to bootstrap a Minecraft server
(vanilla jar or a manually downloaded modpack), plus `eula.txt`,
`server.properties` merge, and a 64x64 `server-icon.png`.

## Usage

```sh
python src/main.py \
  --accept-eula \
  --type manual \
  --destination /data \
  --server-pack-url https://example.com/pack.zip \
  --download-server-jar \
  --server-property "motd=Welcome to the tea party" \
  --server-icon-url https://example.com/icon.png
```

Vanilla:

```sh
python src/main.py --accept-eula --type vanilla --destination /data --version 1.21.1
```

Optional Modrinth mod support:

```sh
python src/main.py \
  --accept-eula --type manual --destination /data \
  --server-pack-url https://example.com/pack.zip \
  --modrinth-game-version 1.21.1 \
  --modrinth-mod alternate-current \
  --modrinth-mod lithium \
  --modrinth-loader neoforge \
  --download-modrinth-mods
```

Mods are NOT downloaded by default. Pass `--download-modrinth-mods` to actually
download the requested mods; without it the tool runs a preflight compatibility
check (loader, game version, required dependencies) and exits without
downloading anything.

### Modrinth flags

- `--modrinth-mod SLUG` (repeatable) — Modrinth project slug to fetch.
- `--modrinth-version SLUG=VERSION` (repeatable) — pin an exact version for a
  requested mod.
- `--modrinth-loader LOADER` — `neoforge` (default), `forge`, `fabric`, `quilt`,
  or `ornithe`.
- `--modrinth-game-version VERSION` — Minecraft version to target, e.g. `1.21.1`.
  Required when `--modrinth-mod` is passed.
- `--download-modrinth-mods` — actually download (into `<destination>/mods/`).
  Without it the CLI only runs preflight.

Preflight validates the pack loader and game version against each requested
mod's Modrinth metadata, warns on existing jars in `mods/` whose filenames
suggest a different game version, and refuses to proceed on incompatibility.

## Flags

- `--accept-eula` — required; accept the EULA.
- `--type` — `vanilla`, `curseforge` (not implemented yet), or `manual`.
- `--destination` — target directory.
- `--pass-if-exists` — skip pack installation if the directory is non-empty.
  Modrinth mods are still verified (and downloaded, if enabled) on top
  of an already installed server.
- `--force-install` — overwrite a non-empty destination.
- `--download-server-jar` — also download the NeoForge server starter jar
  (manual mode).
- `--server-property key=value` (repeatable) — merge into `server.properties`.
- `--server-icon-url URL` — download and resize a `server-icon.png` (64x64).
- `--version` — required for vanilla bootstrap.
- `--server-pack-url URL` — required for manual bootstrap.

## Notes

`server.properties` is only created if the pack does not provide one; custom
`--server-property` values are merged on top of whatever exists.
