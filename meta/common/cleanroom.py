from packaging.version import Version

BASE_DIR = "cleanroom"
VERSIONS_FILE = "cleanroom/versions.json"
COMPONENT = "com.cleanroommc.cleanroom"
GITHUB_REPO = "CleanroomMC/Cleanroom"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
MINECRAFT_VERSION = "1.12.2"

MODERN_CLEANROOM = Version("0.7.0-alpha")
OLD_CLEANROOM = Version("0.3.19-alpha")
ANCIENT_CLEANROOM = Version("0.2.1-alpha")

def format_patch_file_name(tag: str, patch_name: str) -> str:
    return f"cleanroom-{tag}__{patch_name}"
