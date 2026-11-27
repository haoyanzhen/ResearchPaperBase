"""Host-pinned structure source for the separately reported assisted blind build."""
from pathlib import Path
from rpb.adapters.reviewed_table_source import ReviewedTableSource

BUNDLE_SHA256 = "bd42de77361da4e1363847617b13300f974d9dea797929b3a5c4df0cc22e9f29"

def load_table_source():
    raw = Path(__file__).with_name("reviewed-table-bundle.json").read_bytes()
    return ReviewedTableSource(raw, expected_digest=BUNDLE_SHA256)
