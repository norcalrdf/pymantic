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



Command line
============

Run ``pymantic --help`` or ``python -m pymantic --help`` for all commands.
Read from a file or pipe RDF through stdin with an explicit input format.

.. code-block:: sh

    pymantic convert examples/foaf-bond.ttl --to ntriples | pymantic validate --from nt
    pymantic extract page.html --schema-org > page.nq
    pymantic canonicalize page.nq > sorted.nq
    pymantic compare page.nq sorted.nq

HTML extraction requires ``pymantic[html]``. Diagnostics go to stderr.

Requirements
============

``pymantic`` requires Python 3.10 or higher.
``lark`` is used for the Turtle and NTriples parser.
The ``requests`` library is used for HTTP requests and the SPARQL client.
``rdflib`` is required by the SPARQL client as well.
The optional ``jsonld`` extra uses ``jiter`` to decode JSON, ``rfc8785``
to canonicalize JSON literals and ``pywhatwgurl`` to resolve HTML base URLs.
Installing jiter from source requires Rust.
A compatible binary wheel needs no local Rust toolchain.


Install
=======

::

    $ pip install pymantic

This will install ``pymantic`` and all its dependencies. For JSON-LD support,
install the ``jsonld`` extra:

::

    $ pip install 'pymantic[jsonld]'

For JSON-LD extraction from HTML, install ``pymantic[html]``. It includes
the JSON-LD dependencies and Selectolax. XHTML uses the XML parser and
only needs ``pymantic[jsonld]``.


Documentation
=============

Read the `Pymantic documentation <https://pymantic.readthedocs.io/en/latest/>`_
or build it from a checkout using Python 3.14 in a virtual environment.
From the repository root, run::

    $ python -m pip install -r docs/requirements.txt '.[html]'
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
