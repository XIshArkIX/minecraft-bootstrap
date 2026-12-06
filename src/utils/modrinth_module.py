import json
import re
from pathlib import Path

import requests
from tqdm import tqdm

from constants import DEFAULT_HEADERS, HTTP_TIMEOUT
from errors import (
    DownloadError,
    ModCompatibilityError,
    ModrinthApiError,
)
from utils.get_optimal_block_size import safe_get_optimal_block_size
from utils.int_context_manager import IntContextManager

MODRINTH_API_URL = "https://api.modrinth.com/v2"
GAME_VERSION_TOKEN_PATTERN = re.compile(r"\b1\.\d+(?:\.\d+)?\b")


def _request(url: str, *, params=None):
    try:
        response = requests.get(
            url,
            headers=DEFAULT_HEADERS,
            timeout=HTTP_TIMEOUT,
            allow_redirects=True,
            params=params,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ModrinthApiError(f"Modrinth request failed: {exc}") from exc
    try:
        return response.json()
    except ValueError as exc:
        raise ModrinthApiError(
            f"Modrinth returned invalid JSON for {url}") from exc


def fetchModrinthProject(slug: str) -> dict:
    return _request(f"{MODRINTH_API_URL}/project/{slug}")


def fetchModrinthVersions(slug: str, loader: str, gameVersion: str) -> list:
    url = f"{MODRINTH_API_URL}/project/{slug}/version"
    params = {
        "loaders": json.dumps([loader]),
        "game_versions": json.dumps([gameVersion]),
    }
    data = _request(url, params=params)
    if not isinstance(data, list):
        raise ModrinthApiError(
            f"Modrinth returned unexpected payload for project '{slug}'")
    return data


def _selectModrinthVersion(slug: str, versions: list, pin: str | None) -> dict:
    if not versions:
        raise ModCompatibilityError(
            f"No Modrinth version found for '{slug}' "
            "compatible with the requested loader and game version")
    if pin is not None:
        for version in versions:
            if version.get("version_number") == pin:
                return version
        available = ", ".join(str(v.get("version_number")) for v in versions[:5])
        raise ModCompatibilityError(
            f"Pinned version '{pin}' for '{slug}' not found "
            f"(available: {available})")
    return versions[0]


def _resolveRequiredDependencies(slug: str, version: dict, onMissing) -> list:
    """Returns the sorted list of required dependency slugs (or warnings)."""
    missing = []
    for dep in version.get("dependencies", []) or []:
        if dep.get("dependency_type") != "required":
            continue
        projectId = dep.get("project_id")
        if not projectId:
            continue
        try:
            depProject = _request(f"{MODRINTH_API_URL}/project/{projectId}")
            depSlug = depProject.get("slug", projectId)
        except ModrinthApiError:
            depSlug = projectId
        if depSlug not in onMissing:
            missing.append(depSlug)
    return missing


def _gameVersionToken(version: str) -> str | None:
    match = GAME_VERSION_TOKEN_PATTERN.search(version)
    return match.group(0) if match else None


def findExistingModVersionWarnings(destination: Path, gameVersion: str) -> list:
    """Heuristic check of already-installed mods vs the target MC version."""
    warnings = []
    targetToken = _gameVersionToken(gameVersion)
    if targetToken is None:
        return warnings
    modsDir = destination / "mods"
    if not modsDir.is_dir():
        return warnings
    targetMajorMinor = ".".join(targetToken.split(".")[:2])
    for jar in sorted(modsDir.glob("*.jar")):
        for token in GAME_VERSION_TOKEN_PATTERN.findall(jar.name):
            majorMinor = ".".join(token.split(".")[:2])
            if majorMinor != targetMajorMinor:
                warnings.append(
                    f"{jar.name}: filename suggests game version "
                    f"{token} (target: {gameVersion})")
                break
    return warnings


def preflightModrinthMods(
        slugs: list,
        loader: str,
        gameVersion: str,
        pins: dict | None = None,
        destination: Path | None = None) -> list:
    """Validates mods without downloading anything.

    Returns a list of dicts: {slug, title, version_number, filename,
    loader, game_versions, url}. Raises ModCompatibilityError on any
    incompatibility.
    """
    pins = pins or {}
    requested = set(slugs)
    plan = []

    warnings = []
    if destination is not None:
        warnings.extend(findExistingModVersionWarnings(destination, gameVersion))
    for warning in warnings:
        print(f"WARN: {warning}", flush=True)

    for slug in slugs:
        project = fetchModrinthProject(slug)
        title = project.get("title", slug)
        versions = fetchModrinthVersions(slug, loader, gameVersion)
        version = _selectModrinthVersion(slug, versions, pins.get(slug))

        loaderOk = loader in (version.get("loaders") or [loader])
        if not loaderOk:
            raise ModCompatibilityError(
                f"'{title}' ({version.get('version_number')}) does not support "
                f"loader '{loader}' — available: {version.get('loaders')}")

        gameOk = gameVersion in (version.get("game_versions") or [])
        if not gameOk:
            raise ModCompatibilityError(
                f"'{title}' ({version.get('version_number')}) does not list "
                f"game version '{gameVersion}' — available: "
                f"{version.get('game_versions')}")

        missing = _resolveRequiredDependencies(slug, version, requested)
        if missing:
            raise ModCompatibilityError(
                f"'{title}' requires missing dependencies: "
                f"{', '.join(missing)} — ensure they are in the pack or "
                "request them with --modrinth-mod")

        if not version.get("files"):
            raise ModCompatibilityError(
                f"'{title}' version {version.get('version_number')} has no files")
        fileInfo = version["files"][0]

        plan.append({
            "slug": slug,
            "title": title,
            "version_number": version.get("version_number"),
            "filename": fileInfo.get("filename"),
            "url": fileInfo.get("url"),
            "size": fileInfo.get("size", 0),
            "loader": loader,
            "game_version": gameVersion,
        })

    return plan


def downloadModrinthMods(plan: list, destination: Path, force: bool = False) -> None:
    """Downloads a preflight plan into destination/mods."""
    modsDir = destination / "mods"
    modsDir.mkdir(parents=True, exist_ok=True)

    for entry in plan:
        filename = entry["filename"]
        url = entry["url"]
        if not filename or not url:
            raise DownloadError(
                f"Modrinth entry for '{entry['slug']}' has no file URL")

        targetFile = modsDir / filename
        if targetFile.exists() and not force:
            print(f"SKIPPED (exists): {filename}", flush=True)
            continue

        print(f"Downloading {entry['title']} {entry['version_number']}", flush=True)
        try:
            response = requests.get(
                url,
                headers=DEFAULT_HEADERS,
                timeout=HTTP_TIMEOUT,
                allow_redirects=True,
                stream=True,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DownloadError(
                f"Failed to download '{entry['slug']}' from {url}: {exc}") from exc

        contentLength = response.headers.get("content-length")
        try:
            if contentLength is not None:
                with tqdm(total=int(contentLength), unit="iB", unit_scale=True,
                          desc=filename) as bar, \
                     IntContextManager(safe_get_optimal_block_size(destination)) as chunkSize, \
                     open(targetFile, "wb") as file:
                    for chunk in response.iter_content(chunk_size=chunkSize):
                        if chunk:
                            bar.update(len(chunk))
                            file.write(chunk)
            else:
                with open(targetFile, "wb") as file:
                    for chunk in response.iter_content(
                            chunk_size=safe_get_optimal_block_size(destination)):
                        if chunk:
                            file.write(chunk)
        except OSError as exc:
            raise DownloadError(
                f"Failed to write {filename}: {exc}") from exc
        finally:
            response.close()

        print(f"OK: {filename}", flush=True)
