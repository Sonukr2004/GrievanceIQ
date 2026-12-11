"""Fetch the official IndicLID v1.0 fastText model or models into a local cache."""
import argparse
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlretrieve
from zipfile import ZipFile

SOURCES = {
    "native": ("ftn", "ececf5889f8098f69153c0b6e36fc44cbdf679dc601ea469cce2ce2e843452e7"),
    "roman": ("ftr", "683b3083616f609da905e9a2db4e32244a9b960c537215c4dfb68b757191b248"),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("variants", nargs="+", choices=list(SOURCES))
    parser.add_argument("--directory", type=Path, default=Path("ml/artifacts/indiclid"))
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for variant in args.variants:
        code, expected = SOURCES[variant]
        artifact = args.directory / f"{variant}.bin"
        if not artifact.exists():
            pending = artifact.with_suffix(".partial")
            archive = artifact.with_suffix(".zip")
            urlretrieve(f"https://github.com/AI4Bharat/IndicLID/releases/download/v1.0/indiclid-{code}.zip", archive)
            with archive.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"IndicLID {variant} checksum mismatch.")
            with ZipFile(archive) as bundle, bundle.open(f"indiclid-{code}/model_baseline_roman.bin") as source:
                with pending.open("wb") as output:
                    copyfileobj(source, output)
            pending.replace(artifact)
            archive.unlink()
        print(f"INDICLID_{variant.upper()}={artifact.resolve()}")


if __name__ == "__main__":
    main()
