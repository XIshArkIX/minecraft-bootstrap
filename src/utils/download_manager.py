import requests
from constants import DEFAULT_HEADERS, HTTP_TIMEOUT, SERVER_JAR_URL
from pathlib import Path
from tqdm import tqdm

from errors import DownloadError
from utils.get_optimal_block_size import safe_get_optimal_block_size
from utils.int_context_manager import IntContextManager


def downloadServerJar(destination: Path, force: bool = False) -> bool:
    print(
        f"Downloading server jar from {SERVER_JAR_URL}", flush=True)

    server_jar_file = destination / "server.jar"

    if server_jar_file.exists() and not force:
        print("SKIPPED")
        return True

    try:
        response = requests.get(SERVER_JAR_URL, headers=DEFAULT_HEADERS,
                                timeout=HTTP_TIMEOUT, allow_redirects=True, stream=True)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DownloadError(f"Failed to download server jar: {exc}") from exc

    content_length = response.headers.get('content-length')

    try:
        if content_length is not None:
            with tqdm(total=int(content_length), unit='iB', unit_scale=True, desc=server_jar_file.name) as bar, \
                 IntContextManager(safe_get_optimal_block_size(destination)) as efficient_block_size, \
                 open(server_jar_file, 'wb') as file:
                for chunk in response.iter_content(chunk_size=efficient_block_size):
                    if chunk:
                        file.write(chunk)
                        bar.update(len(chunk))
        else:
            with open(server_jar_file, 'wb') as file:
                for chunk in response.iter_content(
                        chunk_size=safe_get_optimal_block_size(destination)):
                    if chunk:
                        file.write(chunk)
    except OSError as exc:
        raise DownloadError(f"Failed to write server jar: {exc}") from exc
    finally:
        response.close()
    return True
