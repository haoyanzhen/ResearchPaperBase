"""Project material duplicate decisions for FR-022."""

from pathlib import PurePath

# Supported P0 file suffixes from the Construction upload contract.
P0_MATERIAL_SUFFIXES = frozenset(
    "pdf doc docx ppt pptx html htm md txt rst yaml yml json toml ipynb py".split()
)

STATIC_TEXT_MATERIAL_TYPES = {"txt": "text/plain", "md": "text/markdown", "rst": "text/x-rst"}
HTML_MATERIAL_TYPES = {"html": "text/html", "htm": "text/html"}
YAML_MATERIAL_TYPES = {"yaml": "application/yaml", "yml": "application/yaml"}
LEGACY_OFFICE_TYPES = {"doc": "application/msword", "ppt": "application/vnd.ms-powerpoint"}
OFFICE_MATERIAL_TYPES = LEGACY_OFFICE_TYPES | {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
SLIDE_MATERIAL_TYPES = frozenset({"ppt", "pptx"})
WORD_MATERIAL_TYPES = frozenset({"doc", "docx"})
MATERIAL_MEDIA_TYPES = (
    STATIC_TEXT_MATERIAL_TYPES
    | HTML_MATERIAL_TYPES
    | YAML_MATERIAL_TYPES
    | OFFICE_MATERIAL_TYPES
    | {
        "json": "application/json",
        "pdf": "application/pdf",
        "toml": "application/toml",
        "ipynb": "application/x-ipynb+json",
        "py": "application/octet-stream",
    }
)


def material_suffix(filename: str) -> str:
    return PurePath(filename).suffix.lower().removeprefix(".")


def material_format_group(content_format: str) -> str:
    if content_format in STATIC_TEXT_MATERIAL_TYPES:
        return "plain_text"
    if content_format in HTML_MATERIAL_TYPES:
        return "html"
    if content_format in YAML_MATERIAL_TYPES:
        return "yaml"
    return content_format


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
