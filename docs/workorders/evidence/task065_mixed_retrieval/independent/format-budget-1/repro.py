
from contextlib import nullcontext
from rpb.adapters.material_retrieval import MaterialRetrieval, resource_lead

class LocalCatalogResponse:
    def request(self, *args):
        return {"success": True, "result":{"count":1,"results":[{"resources": [
            {"name": "Spread", "format": "CSV", "url": "https://catalog.invalid/data.csv"},
            {"name": "Guide", "format": "PDF", "url": "https://catalog.invalid/guide.pdf"},
        ]}]}}

values = MaterialRetrieval(LocalCatalogResponse()).search(
    {"base_url":"https://catalog.invalid"}, lambda: "", "public sample",
    {"published_from": None,"published_until": None}, 1, lambda _: nullcontext()
)
mime = resource_lead({"name": "Opaque PDF", "mimetype": "application/pdf", "url": "https://catalog.invalid/download"})
mime_format = resource_lead({"name": "PDF with MIME label", "format": "application/pdf", "url": "https://catalog.invalid/download/document.pdf"})
print("limit-1:", values)
print("mimetype:", mime)
print("mime in format", mime_format)
assert any(x["availability"] == "download_hint" for x in values["items"])
assert mime["availability"] == "download_hint"
assert mime_format["availability"] == "download_hint"
