========
Pymantic
========
---------------------------------------
Semantic Web and RDF library for Python
---------------------------------------


Quick Start
===========
::

    >>> from pymantic.rdf import *
    >>> from pymantic.parsers import turtle_parser
    >>> import requests
    >>> Resource.prefixes['foaf'] = Prefix('http://xmlns.com/foaf/0.1/')
    >>> graph = turtle_parser.parse(requests.get('https://raw.github.com/norcalrdf/pymantic/master/examples/foaf-bond.ttl').text)
    >>> bond_james = Resource(graph, 'http://example.org/stuff/Bond')
    >>> print("%s knows:" % (bond_james.get_scalar('foaf:name'),))
    >>> for person in bond_james['foaf:knows']:
            print(person.get_scalar('foaf:name'))



Requirements
============

``pymantic`` requires Python 3.10 or higher.
``lark`` is used for the Turtle and NTriples parser.
The ``requests`` library is used for HTTP requests and the SPARQL client.
``rdflib`` is required by the SPARQL client as well.
``pyld`` provides the JSON-LD parser and is installed with the ``jsonld``
extra.


Install
=======

::

    $ pip install pymantic

This will install ``pymantic`` and all its dependencies. For JSON-LD support,
install the ``jsonld`` extra:

::

    $ pip install 'pymantic[jsonld]'


Documentation
=============

Read the `Pymantic documentation <https://pymantic.readthedocs.io/en/latest/>`_
or build it from a checkout using Python 3.14 in a virtual environment.
From the repository root, run::

    $ python -m pip install -r docs/requirements.txt '.[jsonld]'
    $ python -m doctest docs/index.md docs/modules/*.md src/pymantic/primitives.py scripts/docstrings.py
    $ python -m zensical build --clean --strict

Run ``python -m zensical serve`` to preview the documentation locally. Read the Docs
publishes the HTML from ``site/`` on builds of ``main``.

Write guides in Markdown. In Python docstrings, use Sphinx roles such as
:literal:`:py:class:\`Graph\`` and :literal:`:meth:\`Graph.match\``.
The documentation build resolves short names in Python scope. Use a fully
qualified name for objects in other modules and prefix it with a tilde to
display only the final name. The build also formats indented literal blocks
after ``::`` and interactive examples starting with ``>>>``.
