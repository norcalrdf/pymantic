"""Parse JSON-LD into a Dataset with the optional pymantic[jsonld] extra.

The default parser accepts inline contexts and refuses external requests.
Pass document_loader=requests_loader to JSONLDParser to allow HTTP requests
for trusted documents.
"""

try:
    from ._jsonld.loading import RemoteContextsDisabledError, requests_loader
    from ._jsonld.parser import JSONLDParser
    from ._jsonld.schemaorg import Diagnostic
    from ._jsonld.source import JSONLDError, Location
except ModuleNotFoundError as error:
    if error.name != "jiter":
        raise
    raise ImportError(
        f"JSON-LD support requires {error.name}. "
        "Install it with: pip install 'pymantic[jsonld]'"
    ) from error

__all__ = [
    "Diagnostic",
    "JSONLDError",
    "JSONLDParser",
    "Location",
    "PyLDLoader",
    "RemoteContextsDisabledError",
    "UnsafePyLDLoader",
    "jsonld_parser",
    "requests_loader",
    "soup_elements",
]

PyLDLoader = JSONLDParser


def soup_elements(soup):
    """Adapt a Beautiful Soup 4 document for JSON-LD extraction.

    Pass an existing tree to
    `jsonld_parser.parse_html_tree(soup, source=page_url, adapter=soup_elements)`.
    Include all IDs for fragment selection and skip inactive template contents.
    """
    for tag in soup.select("base, script, [id]"):
        if tag.find_parent("template") is None:
            yield tag.name, tag.attrs, tag.string or ""


class UnsafePyLDLoader(PyLDLoader):
    """Allow network document loading by default for trusted inputs."""

    def __init__(self, *args, document_loader=None, **kwargs):
        if document_loader is None:
            document_loader = requests_loader
        super().__init__(*args, document_loader=document_loader, **kwargs)


jsonld_parser = JSONLDParser()
