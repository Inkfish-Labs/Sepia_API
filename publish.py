
import os
import sys
import glob
import subprocess

from dotenv import load_dotenv

def publish(version):
    # Load credentials from .env
    load_dotenv()

    if not os.getenv("TWINE_PASSWORD"):
        raise ValueError("Missing TWINE_PASSWORD in .env")

    if not os.getenv("TWINE_USERNAME"):
        raise ValueError("Missing TWINE_USERNAME in .env")

    # Check build/dist folder for files containing the version
    build_files = glob.glob("dist/*")

    matching_files = [
        file for file in build_files
        if version in os.path.basename(file)
    ]

    if not matching_files:
        raise FileNotFoundError(
            f"No build files found containing version '{version}' in dist/"
        )

    print(f"Found {len(matching_files)} file(s) for version {version}:")

    for file in matching_files:
        print(f"  - {file}")

    # Upload matching files
    subprocess.run(
        [
            sys.executable,
            "-m",
            "twine",
            "upload",
            *matching_files
        ],
        check=True
    )

    print(f"Successfully uploaded version {version}!")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python publish.py <version>")
        sys.exit(1)

    publish(sys.argv[1])
