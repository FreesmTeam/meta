import io
import json
import os
import zipfile
import hashlib

from meta.common import upstream_path, ensure_upstream_dir, default_session
from meta.common.cleanroom import (
    BASE_DIR,
    GITHUB_REPO,
    RELEASES_API_URL,
    VERSIONS_FILE,
    format_patch_file_name,
)
from meta.common.forge import FORGE_COMPONENT
from meta.common.github import fetch_releases
from meta.model import GradleSpecifier, MojangArtifact, MojangLibraryDownloads
from meta.model.github import GitHubReleaseAsset

UPSTREAM_DIR = upstream_path()

ensure_upstream_dir(BASE_DIR)

sess = default_session()

# This is needed for placeholder libraries that override vanilla ones for Cleanroom
EMPTY_JAR = MojangArtifact(
    url="https://raw.githubusercontent.com/FreesmTeam/cache/refs/heads/main/cleanroom/empty.jar",
    sha1="b04f3ee8f5e43fa3b162981b50bb72fe1acabb33",
    size=22,
)


def resolve_cleanroom_universal_artifact(
    zf: zipfile.ZipFile,
    assets: list[GitHubReleaseAsset],
    tag: str
) -> MojangArtifact:
    for asset in assets:
        if asset.name != f"cleanroom-{tag}-universal.jar":
            continue

        bundled_library = zf.read(f"libraries/{asset.name}")
        bundled_sha1    = hashlib.sha1(bundled_library).hexdigest()

        if len(bundled_library) != asset.size:
            raise ValueError("The bundled universal Cleanroom jar does not match the release asset size-wise")

        return MojangArtifact(
            url=asset.browser_download_url,
            sha1=bundled_sha1,
            size=asset.size,
        )

    raise ValueError("Could not find the corresponding release asset for the universal Cleanroom jar")

def resolve_local_libraries(
    zf: zipfile.ZipFile,
    forge_patch: dict,
    assets: list[GitHubReleaseAsset],
    tag: str
):
    for library in forge_patch["libraries"]:
        if library.get("MMC-hint") != "local":
            continue

        if library["name"] == f"com.cleanroommc:cleanroom:{tag}-universal":
            # In the "libraries/" directory of the zip file of Cleanroom,
            # we should see a file similar to 'cleanroom-0.3.13-alpha-universal.jar'.
            #
            # We do not need to extract and store it ourselves as Cleanroom attaches this file
            # in the release assets up until... every time? Note that the library is included in
            # the overwritten 'net.minecraftforge.json' patch with an '"MMC-hint": "local"' hint:
            #
            # {
            #     "name": "com.cleanroommc:cleanroom:0.3.13-alpha-universal",
            #     "MMC-hint": "local"
            # },
            #
            # Which is exactly where we at right now in the code.
            #
            # Since every release asset seems to have such a library jar attached, we could just
            # add it to every Cleanroom patch JSON as an artifact, pointing download URL and sha1
            # to the one extracted from release assets with a format 'cleanroom-{tag}-universal.jar'.
            # However, since 0.3.19-alpha, Cleanroom no longer bundles this file; instead,
            # the library is specified as an artifact downloadable from Cleanroom's own servers:
            #
            # {
            #     "name": "com.cleanroommc:cleanroom:0.5.3-alpha",
            #     "downloads": {
            #         "artifact": {
            #             "path": "com/cleanroommc/cleanroom/0.5.3-alpha/cleanroom-0.5.3-alpha.jar",
            #             "url": "https://repo.cleanroommc.com/releases/com/cleanroommc/cleanroom/0.5.3-alpha/cleanroom-0.5.3-alpha-universal.jar",
            #             "sha1": "d9b6904a851054eb96c2bf5dfe7ec786ec11c36e",
            #             "size": 5340903
            #         }
            #     }
            # },
            #
            # Therefore, instead, we just change the library artifact data directly in the forge patch
            # for entries that match this exact branch, knowing that the GitHub release assets
            # always have a Cleanroom jar attached
            current_artifact=resolve_cleanroom_universal_artifact(zf, assets, tag)
        else:
            # Should be those bundled placeholder libraries, e.g., 'patchy-999999.0-empty.jar'
            library_filename = GradleSpecifier.from_string(library["name"]).filename()
            bundled_library  = zf.read(f"libraries/{library_filename}")
            bundled_sha1     = hashlib.sha1(bundled_library).hexdigest()

            if bundled_sha1 != EMPTY_JAR.sha1:
                raise ValueError("The bundled library that was supposed to be a placeholder does not match the hash of the placeholder file")

            current_artifact=EMPTY_JAR

        library["downloads"] = MojangLibraryDownloads(artifact=current_artifact).dict(exclude_none=True)
        del library["MMC-hint"]

def get_mmc_patches(
    download_url: str,
    assets: list[GitHubReleaseAsset],
    tag: str
) -> dict[str, dict]:
    r = sess.get(download_url)
    r.raise_for_status()

    result = {}

    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        # First, populate all the patches
        for name in zf.namelist():
            if name.startswith("patches/") and name.endswith(".json"):
                result[name.removeprefix("patches/")] = json.loads(zf.read(name))

        # Let us rely on a MMC-hint ("local") as it is only specified
        # for those placeholder libraries and (sometimes) an actual Cleanroom jar file
        resolve_local_libraries(zf, result[f"{FORGE_COMPONENT}.json"], assets, tag)

    return result

def get_download_url(tag: str, assets: list[GitHubReleaseAsset]) -> str | None:
    candidate_old_format = (
        f"https://github.com/{GITHUB_REPO}/releases/download/"
        f"{tag}/Cleanroom-MMC-instance-{tag}.zip"
    )
    candidate_new_format = (
        f"https://github.com/{GITHUB_REPO}/releases/download/"
        f"{tag}/cleanroom-{tag}.zip"
    )

    for asset in assets:
        current = asset.browser_download_url

        if current == candidate_old_format or current == candidate_new_format:
            return current

    return None

def main():
    releases = fetch_releases(RELEASES_API_URL, sess)

    versions = []
    for release in releases:
        tag          = release.tag_name
        published_at = release.published_at
        assets       = release.assets

        download_url = get_download_url(tag, assets)

        if download_url is None:
            print(f"Could not find download links for Cleanroom {tag}")
            continue

        print(f"Downloading Cleanroom {tag}")
        try:
            patches = get_mmc_patches(download_url, assets, tag)
        except Exception as e:
            print(f"  Skipping {tag}: {e}")
            continue

        for patch_name, contents in patches.items():
            contents.setdefault("releaseTime", published_at)
            # For example, 'cleanroom-0.3.13-alpha__net.minecraftforge.json'
            dest = os.path.join(UPSTREAM_DIR, BASE_DIR, format_patch_file_name(tag, patch_name))
            with open(dest, "w", encoding="utf-8") as f:
                json.dump(contents, f, sort_keys=True, indent=4)

        versions.append({"version": tag, "published_at": published_at})

    index_path = os.path.join(UPSTREAM_DIR, VERSIONS_FILE)
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(versions, f, sort_keys=True, indent=4)
    print(f"Wrote index with {len(versions)} versions")


if __name__ == "__main__":
    main()
