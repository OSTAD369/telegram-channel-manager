"""Build a source download with an explicit list of public files."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("bot.py", "requirements.txt", ".env.example", ".gitignore", "README.md", "DEVELOPMENT.md", "SECURITY.md", "CHANGELOG.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT / "dist/telegram-channel-manager.zip")
    output = parser.parse_args().output
    if output.suffix.lower() != ".zip":
        parser.error("output must end in .zip")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, f"telegram-channel-manager/{name}")
    print(output)


if __name__ == "__main__":
    main()
