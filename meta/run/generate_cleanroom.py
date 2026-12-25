import json
import os
from datetime import datetime

from packaging.version import InvalidVersion, Version

from meta.common import launcher_path, upstream_path
from meta.common.cleanroom import (
    BASE_DIR,
    COMPONENT,
    MODERN_CLEANROOM,
    VERSIONS_FILE,
    format_patch_file_name,
)
from meta.common.conflicts import loader_conflicts
from meta.common.forge import FORGE_COMPONENT
from meta.common.mojang import LWJGL_COMPONENT
from meta.model import MetaPackage, MetaVersion
from meta.model.mojang import MojangJavaComponent


def read_patch(tag: str, uid: str) -> MetaVersion:
    filename = format_patch_file_name(tag, f"{uid}.json")

    return MetaVersion.parse_file(
        os.path.join(upstream_path(), BASE_DIR, filename)
    )

def generate_modern(entry: dict[str, str]) -> tuple[MetaVersion, MetaVersion]:
    tag       = entry["version"]
    cleanroom = read_patch(tag, FORGE_COMPONENT)
    lwjgl     = read_patch(tag, LWJGL_COMPONENT)

    found = False

    for dependency in cleanroom.requires or []:
        if dependency.uid == lwjgl.uid and dependency.equals == lwjgl.version:
            found = True

            break

    # The LWJGL dependency must not be LWJGL3 (even though it is actually lwjgl of version 3)
    if lwjgl.uid != LWJGL_COMPONENT or not found:
        raise ValueError(f"Cleanroom {tag} does not require the bundled LWJGL patch")

    cleanroom.uid          = COMPONENT
    cleanroom.name         = "Cleanroom"
    cleanroom.version      = tag
    cleanroom.type         = "alpha"
    cleanroom.release_time = datetime.fromisoformat(entry["published_at"])
    cleanroom.conflicts    = loader_conflicts([COMPONENT])

    # 0.7.0-alpha and some other modern versions do not specify 'compatibleJavaName',
    # so instances default to 'jre-legacy' because of the vanilla Minecraft patch for 1.12.2
    if cleanroom.compatible_java_majors == [25] and not cleanroom.compatible_java_name:
        cleanroom.compatible_java_name = MojangJavaComponent.Epsilon.value

    return cleanroom, lwjgl


def main():
    launcher_dir = launcher_path()
    upstream_dir = upstream_path()

    index_path = os.path.join(upstream_dir, VERSIONS_FILE)
    with open(index_path, "r", encoding="utf-8") as f:
        index = json.load(f)

    recommended: str | None = None
    lwjgl_versions: dict[str, MetaVersion] = {}

    for entry in index:
        tag = entry["version"]
        try:
            version = Version(tag)
        except InvalidVersion:
            print(f"Skipping invalid Cleanroom version {tag}")
            continue

        # TODO support all versions
        if version < MODERN_CLEANROOM:
            print(f"TODO Skipping unsupported Cleanroom {tag}")
            continue

        cleanroom, lwjgl = generate_modern(entry)

        print(f"Processing Cleanroom {tag} with LWJGL {lwjgl.version}")
        cleanroom.write(os.path.join(launcher_dir, COMPONENT, f"{tag}.json"))
        lwjgl_versions.setdefault(lwjgl.version, lwjgl)

        if recommended is None:
            recommended = tag

    for lwjgl in lwjgl_versions.values():
        lwjgl.write(os.path.join(launcher_dir, LWJGL_COMPONENT, f"{lwjgl.version}.json"))

    package = MetaPackage(
        uid=COMPONENT,
        name="Cleanroom",
        recommended=[recommended] if recommended else [],
        description=(
            "Cleanroom is a Forge-compatible mod loader for Minecraft 1.12.2 "
            "with support for modern Java (Java 25+)."
        ),
        project_url="https://github.com/CleanroomMC/Cleanroom",
        authors=["CleanroomMC"],
    )
    package.write(os.path.join(launcher_dir, COMPONENT, "package.json"))
    print(f"Done. Recommended: {recommended or 'none'}")


if __name__ == "__main__":
    main()
