"""Provision the two fixed English Flair checkpoints outside the research request path."""

import argparse
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

WEIGHTS = {
    "lm-news-english-forward-1024-v0.2rc.pt": (
        "74920540bf4b20d1385d0bfdbd6737a636d7214c9a01eea8438524e795cc010c"
    ),
    "lm-news-english-backward-1024-v0.2rc.pt": (
        "3335382c94fddd54e438d630f2b8d66a3b81bd6a309319d9d497d1fb70b5d32d"
    ),
}
MODEL_URL = "https://flair.informatik.hu-berlin.de/resources/embeddings/flair/"


def cache_directory():
    return Path(os.getenv("RPB_DEHYPHEN_CACHE") or Path.home() / ".cache/rpb/dehyphen")


def copy_verified(source, destination, digest):
    hasher = hashlib.sha256()
    with destination.open("wb") as out:
        while block := source.read(1024 * 1024):
            hasher.update(block)
            out.write(block)
    if hasher.hexdigest() != digest:
        raise ValueError("dehyphen model SHA-256 differs from the configured release")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=cache_directory())
    parser.add_argument("--from-cache", type=Path, help="Import previously downloaded weights")
    args = parser.parse_args()
    target = args.cache / "embeddings"
    target.mkdir(parents=True, exist_ok=True)
    for name, digest in WEIGHTS.items():
        with NamedTemporaryFile(dir=target, delete=False) as tmp:
            part = Path(tmp.name)
        try:
            with (
                (args.from_cache / "embeddings" / name).open("rb")
                if args.from_cache
                else urlopen(MODEL_URL + name, timeout=90)
            ) as source:
                copy_verified(source, part, digest)
            part.replace(target / name)
        finally:
            part.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
