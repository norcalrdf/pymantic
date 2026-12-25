r"""Render Pymantic's reStructuredText docstrings during the Zensical build.

Run from the repository root with `python -m doctest scripts/docstrings.py`.

>>> from griffe import load, load_extensions
>>> package = load("pymantic", search_paths=["src"], extensions=load_extensions(Docstrings()))
>>> graph = package["primitives.Graph"]
>>> package["primitives.RDFEnvironment.createBlankNode"].docstring.value
'Create a new [`BlankNode`][pymantic.primitives.BlankNode].'
>>> render(":py:meth:`Graph.toArray`", graph)
'[`Graph.toArray`][pymantic.primitives.Graph.toArray]'
>>> render(":meth:`bare_literals`", package["rdf.Resource.objects_by_lang"])
'[`bare_literals`][pymantic.rdf.Resource.bare_literals]'
>>> render(":class:`~pymantic.primitives.Graph`", graph)
'[`Graph`][pymantic.primitives.Graph]'
>>> render(":func:`parse_curie`", graph)
'[`parse_curie`][pymantic.primitives.parse_curie]'
>>> render("``:class:`Graph```", graph)
'``:class:`Graph```'
>>> render(":doc:`/line-trig`", graph)
'[Line-TriG](../line-trig.md)'
>>> render(":doc:`/graph-comparison` and :data:`EMPTY_GRAPH`", graph)
'[Graph comparison](../graph-comparison.md) and `EMPTY_GRAPH`'
>>> render(":func:`functools.partial`", graph)
'[`functools.partial`](https://docs.python.org/3/library/functools.html#functools.partial)'
>>> render(":meth:`str.translate`", graph)
'[`str.translate`](https://docs.python.org/3/library/stdtypes.html#str.translate)'
>>> print(render("Usage::\n\n  x = 1\n\n  print(':class:`Graph`')", graph))
Usage:
<BLANKLINE>
```python
x = 1
<BLANKLINE>
print(':class:`Graph`')
```
>>> render(">>> len(Graph())\n0", graph).splitlines()
['```pycon', '>>> len(Graph())', '0', '```']
"""

import griffe
import re
from textwrap import dedent

ROLE = re.compile(
    r"(?<!`):(?:py:)?(class|meth|func|mod|attr|data|doc):`(~?)([\w./-]+)`"
)


def render(text, obj):
    """Resolve Python roles in prose and fence literal blocks and examples."""

    def link(match):
        role, short, name = match.groups()
        if role == "doc":
            page = name.lstrip("/")
            title = (
                "Line-TriG"
                if page == "line-trig"
                else page.replace("-", " ").capitalize()
            )
            return f"[{title}](../{page}.md)"
        if role == "data":
            return f"`{name}`"
        first, dot, rest = name.partition(".")
        module = {"str": "stdtypes", "functools": "functools"}.get(first)
        if module:
            return f"[`{name}`](https://docs.python.org/3/library/{module}.html#{name})"
        target = name if first == obj.package.name else obj.resolve(first) + dot + rest
        label = name.split(".")[-1] if short else name
        return f"[`{label}`][{target}]"

    paragraphs = text.split("\n\n")
    result = []
    i = 0
    while i < len(paragraphs):
        paragraph = paragraphs[i]
        i += 1
        if paragraph.startswith(">>> "):
            result.append(f"```pycon\n{paragraph}\n```")
        elif (
            paragraph.endswith("::")
            and i < len(paragraphs)
            and paragraphs[i].startswith(" ")
        ):
            if paragraph != "::":
                result.append(ROLE.sub(link, paragraph[:-1]))
            start = i
            while i < len(paragraphs) and paragraphs[i].startswith(" "):
                i += 1
            code = dedent("\n\n".join(paragraphs[start:i]))
            result.append(f"```python\n{code}\n```")
        else:
            result.append(ROLE.sub(link, paragraph))
    return "\n\n".join(result)


class Docstrings(griffe.Extension):
    """Resolve names once Griffe has collected all members of the package."""

    def on_object(self, *, obj, **kwargs):
        if obj.docstring:
            obj.docstring.value = render(obj.docstring.value, obj)
