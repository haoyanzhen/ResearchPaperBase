"""Project material duplicate decisions for FR-022."""

from pathlib import PurePath

# Supported P0 file suffixes from the Construction upload contract.
P0_MATERIAL_SUFFIXES = frozenset(
    "pdf doc docx ppt pptx html htm md txt rst yaml yml json toml ipynb py".split()
)

STATIC_TEXT_MATERIAL_TYPES = {"txt": "text/plain", "md": "text/markdown", "rst": "text/x-rst"}


def material_suffix(filename: str) -> str:
    return PurePath(filename).suffix.lower().removeprefix(".")


def material_format_group(content_format: str) -> str:
    return "plain_text" if content_format in {"txt", "md", "rst"} else content_format


def normalized_material_title(title: str) -> str:
    """Preserve meaningful punctuation and remove one recognized final suffix."""
    normalized = " ".join(title.casefold().split())
    stem, separator, extension = normalized.rpartition(".")
    if separator and extension in P0_MATERIAL_SUFFIXES:
        return stem.rstrip()
    return normalized


def classify_material_match(title: str, existing_title: str) -> str:
    """Compare titles within the same project and format group."""
    key = normalized_material_title(title)
    existing_key = normalized_material_title(existing_title)
    if not key or not existing_key:
        return "needs_review"
    return "duplicate" if key == existing_key else "distinct"
