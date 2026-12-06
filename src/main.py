import argparse
import sys
from pathlib import Path
from typing import Dict
from errors import ApplicationError
from constants import ServerType
from utils.server_customization import downloadServerIcon, customizeServerProperties
from utils.vanilla_module import vanillaBootstrap
from utils.manual_module import manualBootstrap
from utils.download_manager import downloadServerJar
from utils.modrinth_module import downloadModrinthMods, preflightModrinthMods

parser = argparse.ArgumentParser(description="Playtime Minecraft Bootstrap")
parser.add_argument("--accept-eula",
                    action="store_true",
                    help="Accept the EULA")
parser.add_argument("--type", type=str, required=True,
                    choices=[st.toString().lower() for st in ServerType],
                    help="The type of server to bootstrap")
parser.add_argument("--destination", type=str, required=True,
                    help="The destination of the server to bootstrap")
parser.add_argument("--version", type=str,
                    help="The Minecraft version to bootstrap (vanilla)")
parser.add_argument("--server-pack-url", type=str,
                    help="The URL of the server pack to bootstrap (manual)")
parser.add_argument("--server-icon-url", type=str,
                    help="The URL of the server icon to use")
parser.add_argument("--pass-if-exists", action="store_true",
                    help="Pass if the modpack already exists in the destination directory")
parser.add_argument("--force-install", action="store_true",
                    help="Force the installation of the server")
parser.add_argument("--download-server-jar", action="store_true",
                    help="Download the server jar")
parser.add_argument("--server-property",
                    dest="server_properties",
                    action="append",
                    default=[],
                    metavar="key=value",
                    help="Override entries in server.properties (can be passed multiple times)")
parser.add_argument("--modrinth-mod",
                    action="append",
                    default=[],
                    metavar="SLUG",
                    help="Modrinth project slug to fetch (can be passed multiple times)")
parser.add_argument("--modrinth-version",
                    action="append",
                    default=[],
                    metavar="SLUG=VERSION",
                    help="Pin a specific Modrinth version for a mod (can be passed multiple times)")
parser.add_argument("--modrinth-loader", type=str, default="neoforge",
                    choices=["neoforge", "forge", "fabric", "quilt", "ornithe"],
                    help="Loader to filter Modrinth mods for (default: neoforge)")
parser.add_argument("--modrinth-game-version", type=str,
                    help="Minecraft version to target (required when --modrinth-mod is passed)")
parser.add_argument("--download-modrinth-mods", action="store_true",
                    help="Actually download the requested Modrinth mods (default: preflight check only)")


def buildServerProperties(pairs: list[str]) -> Dict[str, str]:
    config: Dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            parser.error(f"Server property must look like key=value: {pair}")
        key, value = pair.split("=", 1)
        config[key.strip()] = value.strip()
    return config


def parseVersionPins(pairs: list[str], requestedSlugs: list[str]) -> Dict[str, str]:
    pins: Dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            parser.error(f"Modrinth version pin must look like SLUG=VERSION: {pair}")
        slug, version = pair.split("=", 1)
        slug = slug.strip()
        version = version.strip()
        if slug not in requestedSlugs:
            parser.error(
                f"Version pin for '{slug}' has no matching --modrinth-mod slug")
        if slug in pins:
            parser.error(f"Duplicate version pin for '{slug}'")
        pins[slug] = version
    return pins


if __name__ == "__main__":
    try:
        args = parser.parse_args()

        if not args.accept_eula:
            parser.error(
                "The EULA must be accepted to bootstrap a server (--accept-eula)")

        serverType = ServerType.fromString(args.type.upper())
        if serverType is None:
            parser.error(f"Unknown server type: {args.type}")

        # Validate Modrinth flags before doing any downloads
        if args.modrinth_mod:
            if args.modrinth_game_version is None:
                parser.error(
                    "--modrinth-game-version is required when --modrinth-mod is passed")
            pins = parseVersionPins(args.modrinth_version, args.modrinth_mod)
        else:
            pins = {}

        destination = Path(args.destination)
        destination.mkdir(parents=True, exist_ok=True)

        files = destination.glob("*")
        has_files = any([file.name != "eula.txt" for file in files])

        skip_pack_install = False
        if has_files:
            if args.pass_if_exists:
                skip_pack_install = True
            elif not args.force_install:
                parser.error(
                    "The destination directory is not empty. Use --force-install to overwrite it")

        if not skip_pack_install:
            eula_file = destination / "eula.txt"
            if not eula_file.exists():
                eula_file.write_text(
                    "#By changing the setting below to TRUE you are indicating your agreement to our EULA (https://aka.ms/MinecraftEULA).\neula=true")

            if serverType == ServerType.VANILLA:
                if args.version is None:
                    parser.error(
                        "The Minecraft version is required for vanilla bootstrap")

                vanillaBootstrap(args.version, destination)
            elif serverType == ServerType.MANUAL:
                if args.server_pack_url is None:
                    parser.error(
                        "The server pack URL is required for manual bootstrap")

                manualBootstrap(args.server_pack_url, destination)

                if args.download_server_jar:
                    downloadServerJar(destination, args.force_install)
            elif serverType == ServerType.CURSEFORGE:
                parser.error(
                    "CurseForge bootstrap is not implemented yet")
        else:
            print("Pack already installed, skipping pack installation", flush=True)

        # Modrinth mods (optional) - preflight always, download only with
        # the explicit --download-modrinth-mods flag.
        # Runs even when the pack already exists (--pass-if-exists) so that
        # new mods can be added on top of an installed server.
        if args.modrinth_mod:
            plan = preflightModrinthMods(
                args.modrinth_mod,
                args.modrinth_loader,
                args.modrinth_game_version,
                pins,
                destination,
            )
            for entry in plan:
                print(
                    f"Modrinth plan: {entry['title']} "
                    f"{entry['version_number']} ({entry['filename']})", flush=True)
            if args.download_modrinth_mods:
                downloadModrinthMods(plan, destination, args.force_install)
            else:
                print(
                    "Preflight passed. To download these mods, pass "
                    "--download-modrinth-mods.", flush=True)

        if not skip_pack_install:
            serverProperties = buildServerProperties(args.server_properties)
            customizeServerProperties(destination, serverProperties)

            if args.server_icon_url is not None:
                downloadServerIcon(args.server_icon_url,
                                   destination)

    except ApplicationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
