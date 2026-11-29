
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import webbrowser

from pathlib import Path
from datetime import datetime

from packaging.version import Version, InvalidVersion

from version import APP_VERSION
from db.config import DB_NAME
from db.database import get_app_data_directory, get_database_path


# ---------------------------------------------------------
# APPLICATION SETTINGS
# ---------------------------------------------------------

APP_NAME = "MyBook Manager"

GITHUB_REPO = "cwilliamson29/MyBook-Manager"

GITHUB_API_URL = (
    f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
)

# Match your actual Inno Setup installer naming convention.
# Examples:
# MyBook_Manager_Setup_1.2.1.exe
# MyBook_Manager_Setup.exe
INSTALLER_PATTERN = re.compile(
    r"^MyBook_Manager_Setup(?:_[0-9A-Za-z.+-]+)?\.exe$",
    re.IGNORECASE
)

DB_PATH = get_database_path(DB_NAME)

CONFIG_DIRECTORY = get_app_data_directory()
CONFIG_FILE = CONFIG_DIRECTORY / "updater_config.json"

BACKUP_DIRECTORY = CONFIG_DIRECTORY / "backups"


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

def load_updater_config():
    default_config = {
        "auto_check_on_startup": True,
        "last_check_timestamp": None,
        "ignored_versions": []
    }

    if not CONFIG_FILE.exists():
        return default_config

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            saved_config = json.load(file)

        if not isinstance(saved_config, dict):
            return default_config

        default_config.update(saved_config)
        return default_config

    except (OSError, json.JSONDecodeError):
        return default_config


def save_updater_config(config):
    try:
        CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)

        temp_file = CONFIG_FILE.with_suffix(".tmp")

        with open(temp_file, "w", encoding="utf-8") as file:
            json.dump(config, file, indent=4)

        os.replace(temp_file, CONFIG_FILE)

        return True

    except OSError as error:
        print(f"Could not save updater configuration: {error}")
        return False


# ---------------------------------------------------------
# VERSION HANDLING
# ---------------------------------------------------------

def get_current_version():
    return APP_VERSION


def parse_version(version_string):
    cleaned = str(version_string).strip()

    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:]

    return Version(cleaned)


def is_version_newer(latest_version, current_version=None):
    if current_version is None:
        current_version = APP_VERSION

    try:
        return (
            parse_version(latest_version)
            > parse_version(current_version)
        )

    except InvalidVersion:
        return False


# ---------------------------------------------------------
# GITHUB RELEASE CHECKING
# ---------------------------------------------------------

def check_for_updates(timeout=15):
    """
    Check GitHub for the latest stable release.

    Returns a dictionary containing release information.
    """

    headers = {
        "User-Agent": f"MyBookManager-Updater/{APP_VERSION}",
        "Accept": "application/vnd.github+json"
    }

    request = urllib.request.Request(
        GITHUB_API_URL,
        headers=headers
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout
        ) as response:

            release_data = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:

        if error.code == 404:
            return {
                "success": False,
                "error": "No published stable release was found."
            }

        if error.code == 403:
            return {
                "success": False,
                "error": "GitHub API rate limit reached."
            }

        return {
            "success": False,
            "error": f"GitHub returned HTTP {error.code}."
        }

    except Exception as error:
        return {
            "success": False,
            "error": f"Unable to check for updates: {error}"
        }

    # Record the successful check.
    config = load_updater_config()
    config["last_check_timestamp"] = datetime.now().isoformat()
    save_updater_config(config)

    # The latest endpoint normally excludes prereleases and drafts.
    # Keep these checks as additional safeguards.
    if release_data.get("draft") or release_data.get("prerelease"):
        return {
            "success": False,
            "error": "The returned release is not a stable release."
        }

    tag_name = release_data.get("tag_name", "").strip()

    if not tag_name:
        return {
            "success": False,
            "error": "GitHub release does not contain a version tag."
        }

    latest_version = tag_name.lstrip("vV")

    try:
        latest_parsed = parse_version(latest_version)
        current_parsed = parse_version(APP_VERSION)

    except InvalidVersion:
        return {
            "success": False,
            "error": f"Invalid release version: {latest_version}"
        }

    config = load_updater_config()
    ignored_versions = config.get("ignored_versions", [])

    update_available = latest_parsed > current_parsed

    if latest_version in ignored_versions:
        update_available = False

    assets = release_data.get("assets", [])

    installer = find_windows_installer(
        assets,
        latest_version
    )

    return {
        "success": True,
        "update_available": update_available,
        "current_version": APP_VERSION,
        "latest_version": latest_version,
        "release_name": release_data.get("name") or tag_name,
        "release_notes": release_data.get("body") or "No release notes provided.",
        "published_at": release_data.get("published_at"),
        "release_url": release_data.get("html_url"),
        "installer": installer,
        "repo": GITHUB_REPO
    }
def open_release_page(url=None):
    target = url or (
        f"https://github.com/{GITHUB_REPO}/releases"
    )

    webbrowser.open(target)

# ---------------------------------------------------------
# FIND WINDOWS INSTALLER
# ---------------------------------------------------------

def find_windows_installer(assets, release_version):
    """
    Find the Inno Setup installer for the current release.

    Preferred filename:
    MyBook_Manager_Setup_1.2.1.exe

    Also accepts:
    MyBook_Manager_Setup.exe
    """

    if platform.system() != "Windows":
        return None

    matching_assets = []

    for asset in assets:

        name = asset.get("name", "")

        if not INSTALLER_PATTERN.fullmatch(name):
            continue

        download_url = asset.get("browser_download_url")

        if not download_url:
            continue

        # If the installer includes a version in its filename,
        # require that it matches the release version.
        version_match = re.search(
            r"_([0-9][0-9A-Za-z.+-]*)\.exe$",
            name,
            re.IGNORECASE
        )

        if version_match:
            try:
                asset_version = parse_version(version_match.group(1))
                expected_version = parse_version(release_version)

                if asset_version != expected_version:
                    continue

            except InvalidVersion:
                continue

        matching_assets.append({
            "name": name,
            "download_url": download_url,
            "size": asset.get("size", 0),
            "digest": asset.get("digest")
        })

    if not matching_assets:
        return None

    # Prefer a versioned installer over an unversioned one.
    matching_assets.sort(
        key=lambda item: "_" in item["name"],
        reverse=True
    )

    return matching_assets[0]


# ---------------------------------------------------------
# DOWNLOAD INSTALLER
# ---------------------------------------------------------

def download_update_package(
    installer_info,
    progress_callback=None,
    cancel_check=None,
    timeout=30
):
    """
    Download the installer to a temporary directory.

    Returns:
        Path to downloaded installer, or None if unsuccessful.
    """

    if not installer_info:
        raise ValueError("No compatible installer was found.")

    download_url = installer_info["download_url"]
    installer_name = Path(installer_info["name"]).name

    download_directory = Path(
        tempfile.mkdtemp(prefix="mybook_update_")
    )

    destination = download_directory / installer_name
    partial_file = destination.with_suffix(".download")

    request = urllib.request.Request(
        download_url,
        headers={
            "User-Agent": f"MyBookManager-Updater/{APP_VERSION}"
        }
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout
        ) as response:

            total_size = int(
                response.headers.get("Content-Length", 0)
            )

            downloaded = 0

            with open(partial_file, "wb") as file:

                while True:

                    if cancel_check and cancel_check():
                        raise InterruptedError(
                            "Download cancelled."
                        )

                    chunk = response.read(65536)

                    if not chunk:
                        break

                    file.write(chunk)
                    downloaded += len(chunk)

                    if progress_callback:
                        percent = (
                            downloaded / total_size * 100
                            if total_size > 0
                            else 0
                        )

                        progress_callback(
                            downloaded,
                            total_size,
                            percent
                        )

        if total_size and downloaded != total_size:
            raise IOError("Downloaded file size does not match.")

        # Verify GitHub's SHA-256 digest if available.
        expected_digest = installer_info.get("digest")

        if expected_digest:
            if not expected_digest.startswith("sha256:"):
                raise ValueError("Unsupported installer digest format.")

            expected_hash = expected_digest.split(":", 1)[1]

            sha256 = hashlib.sha256()

            with open(partial_file, "rb") as file:
                for chunk in iter(
                    lambda: file.read(1024 * 1024),
                    b""
                ):
                    sha256.update(chunk)

            if sha256.hexdigest().lower() != expected_hash.lower():
                raise ValueError("Installer SHA-256 verification failed.")

        os.replace(partial_file, destination)

        return destination

    except Exception:
        shutil.rmtree(download_directory, ignore_errors=True)
        raise


# ---------------------------------------------------------
# DATABASE BACKUP
# ---------------------------------------------------------

def create_safety_database_backup():
    """
    Create a SQLite-consistent backup before installing an update.
    """

    if not DB_PATH.exists():
        return None

    try:
        BACKUP_DIRECTORY.mkdir(
            parents=True,
            exist_ok=True
        )

        timestamp = datetime.now().strftime(
            "%Y-%m-%d_%H-%M-%S"
        )

        backup_path = (
            BACKUP_DIRECTORY
            / f"pre_update_backup_{timestamp}.db"
        )

        with sqlite3.connect(str(DB_PATH)) as source:
            with sqlite3.connect(str(backup_path)) as destination:
                source.backup(destination)

        return backup_path

    except Exception as error:
        raise RuntimeError(
            f"Could not back up the database: {error}"
        ) from error


# ---------------------------------------------------------
# LAUNCH INSTALLER
# ---------------------------------------------------------

def launch_update_installer(installer_path):
    """
    Start the Inno Setup installer.

    The caller must close the application immediately after
    this function returns successfully.
    """

    if platform.system() != "Windows":
        raise RuntimeError(
            "The Inno Setup updater currently supports Windows only."
        )

    installer_path = Path(installer_path)

    if not installer_path.exists():
        raise FileNotFoundError(
            f"Installer not found: {installer_path}"
        )

    if installer_path.suffix.lower() != ".exe":
        raise ValueError("Invalid Windows installer file.")

    # Launch the installer visibly.
    # Inno Setup will handle replacing installed application files.
    process = subprocess.Popen([
        str(installer_path),
        "/CLOSEAPPLICATIONS"
    ])

    return process


# ---------------------------------------------------------
# COMPLETE UPDATE WORKFLOW
# ---------------------------------------------------------

def prepare_update(
    release_info,
    progress_callback=None,
    cancel_check=None,
    status_callback=None
):
    """
    Download the update and create a database backup.

    This function does not close the application or launch
    the installer. Call launch_update_installer() afterward.
    """

    if not release_info.get("success"):
        raise RuntimeError("Invalid release information.")

    if not release_info.get("update_available"):
        raise RuntimeError("No update is available.")

    installer = release_info.get("installer")

    if not installer:
        raise RuntimeError(
            "No compatible Windows installer was attached "
            "to the GitHub release."
        )

    if status_callback:
        status_callback("Creating database backup...")

    backup_path = create_safety_database_backup()

    if status_callback:
        status_callback("Downloading update...")

    installer_path = download_update_package(
        installer,
        progress_callback=progress_callback,
        cancel_check=cancel_check
    )

    return {
        "success": True,
        "installer_path": installer_path,
        "backup_path": backup_path,
        "version": release_info["latest_version"]
    }


# ---------------------------------------------------------
# IGNORE RELEASE
# ---------------------------------------------------------

def ignore_version(version_string):
    config = load_updater_config()

    ignored = config.setdefault("ignored_versions", [])

    if version_string not in ignored:
        ignored.append(version_string)

    return save_updater_config(config)



def launch_update_installer(installer_path):
    """
    Launch the downloaded Inno Setup installer.

    The application should close after the installer
    has successfully started.
    """
    installer_path = Path(installer_path)

    if not installer_path.exists():
        raise FileNotFoundError(
            f"Update installer not found: {installer_path}"
        )

    if platform.system() != "Windows":
        raise OSError(
            "The Windows installer can only run on Windows."
        )

    try:
        process = subprocess.Popen(
            [str(installer_path)],
            cwd=str(installer_path.parent)
        )

        return process

    except Exception as exc:
        raise RuntimeError(
            f"Unable to launch update installer: {exc}"
        ) from exc
