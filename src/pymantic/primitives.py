__all__ = [
    "Triple",
    "Quad",
    "q_as_t",
    "t_as_q",
    "Literal",
    "XSD_STRING",
    "RDF_LANGSTRING",
    "RDF_DIRLANGSTRING",
    "NamedNode",
    "Prefix",
    "BlankNode",
    "Graph",
    "Dataset",
    "PrefixMap",
    "TermMap",
    "is_language",
    "lang_match",
    "Profile",
    "UnknownSchemeWarning",
]

import collections
from contextlib import nullcontext
import datetime
import inspect
import itertools
from operator import itemgetter
import os
import threading
import warnings

from pymantic.serializers import (
    _nt_line,
    iri_escape,
    nt_escape,
    validate_language,
)
from pymantic.term_dictionary import TermDictionary
from pymantic.triple_index import ChangeCounter, TripleIndex
from pymantic.uri_schemes import schemes as registered_schemes
from pymantic.util import ABSOLUTE_IRI, split_compact_iri

# Builds a Triple without the Python-level __new__, for the hot read paths.
_new_triple = tuple.__new__

_DATASET_CHANGED = "Dataset changed during iteration"

# Raised by whatever refuses to put a quad in a Graph.
GRAPH_HOLDS_TRIPLES = "a Graph holds triples; use a Dataset for quads"
DATASET_HOLDS_QUADS = "a Dataset holds quads; add triples to one of its graphs"

# addAll adds this many triples or quads per hold of the lock, so a long
# stream neither takes the lock per triple nor holds it while the stream
# produces the next ones.
_ADD_BATCH = 1024


def _add_in_batches(source, lock, add_batch):
    """Read `source` in batches of _ADD_BATCH, adding each with `lock` held.

    Each batch is added by calling `add_batch(batch)`. If reading the source
    raises, what it produced before is added first, so a parser that fails
    part way keeps the statements before the error, as adding them one by
    one would. The source's error is the one raised, even if adding that
    batch fails too; the batch's error is then its context.
    """
    items = iter(source)
    while True:
        batch = []
        try:
            for item in items:
                batch.append(item)
                if len(batch) == _ADD_BATCH:
                    break
        except BaseException as source_error:
            if batch:
                try:
                    with lock:
                        add_batch(batch)
                except BaseException:
                    # Raised here, the source's error takes the batch's
                    # as its context.
                    raise source_error
            raise
        if batch:
            with lock:
                add_batch(batch)
        if len(batch) < _ADD_BATCH:
            return


def is_language(lang):
    """Return whether lang can be a language: anything but a NamedNode.

    The tag itself is not checked.
    """
    if isinstance(lang, NamedNode):
        return False
    return True


def lang_match(lang1, lang2):
    """Determine if two languages are, in fact, the same language.

    E.g. en is the same as en-us and en-uk.
    """
    if lang1 is None and lang2 is None:
        return True
    elif lang1 is None or lang2 is None:
        return False
    lang1 = lang1.partition("-")
    lang2 = lang2.partition("-")
    return lang1[0] == lang2[0] and (
        lang1[2] == "" or lang2[2] == "" or lang1[2] == lang2[2]
    )


class Triple(tuple):
    """An RDF Triple: Triple(subject, predicate, object).

    The Triple interface represents an RDF Triple. The stringification of a
    Triple results in an N-Triples line.
    """

    __slots__ = ()

    _fields = ("subject", "predicate", "object")

    def __new__(_cls, subject, predicate, object):
        return tuple.__new__(_cls, (subject, predicate, object))

    @classmethod
    def _make(cls, iterable, new=tuple.__new__, len=len):
        """Make a new Triple object from a sequence or iterable."""
        result = new(cls, iterable)
        if len(result) != 3:
            raise TypeError("Expected 3 arguments, got %d" % len(result))
        return result

    def __repr__(self):
        return "Triple(subject=%r, predicate=%r, object=%r)" % self

    def _asdict(t):
        """Return a new dict which maps field names to their values."""
        return {"subject": t[0], "predicate": t[1], "object": t[2]}

    def _replace(_self, **kwds):
        """Return a new Triple object replacing specified fields with new values."""
        result = _self._make(map(kwds.pop, ("subject", "predicate", "object"), _self))
        if kwds:
            raise ValueError("Got unexpected field names: %r" % kwds.keys())
        return result

    def __getnewargs__(self):
        return tuple(self)

    subject = property(itemgetter(0))
    predicate = property(itemgetter(1))
    object = property(itemgetter(2))

    interfaceName = "Triple"

    def toNT(self):
        """Return the N-Triples representation of this triple as a triple term."""
        return f"<<( {self.subject.toNT()} {self.predicate.toNT()} {self.object.toNT()} )>>"

    def __str__(self):
        return _nt_line(*self)

    def toString(self):
        return str(self)


class Quad(tuple):
    """An RDF Quad: Quad(subject, predicate, object, graph)."""

    __slots__ = ()

    _fields = ("subject", "predicate", "object", "graph")

    def __new__(_cls, subject, predicate, object, graph):
        return tuple.__new__(_cls, (subject, predicate, object, graph))

    @classmethod
    def _make(cls, iterable, new=tuple.__new__, len=len):
        """Make a new Quad object from a sequence or iterable."""
        result = new(cls, iterable)
        if len(result) != 4:
            raise TypeError("Expected 4 arguments, got %d" % len(result))
        return result

    def __repr__(self):
        return "Quad(subject=%r, predicate=%r, object=%r, graph=%r)" % self

    def _asdict(t):
        """Return a new dict which maps field names to their values."""
        return {
            "subject": t[0],
            "predicate": t[1],
            "object": t[2],
            "graph": t[3],
        }

    def _replace(_self, **kwds):
        """Return a new Quad object replacing specified fields with new values."""
        result = _self._make(
            map(kwds.pop, ("subject", "predicate", "object", "graph"), _self)
        )
        if kwds:
            raise ValueError("Got unexpected field names: %r" % kwds.keys())
        return result

    def __getnewargs__(self):
        return tuple(self)

    subject = property(itemgetter(0))
    predicate = property(itemgetter(1))
    object = property(itemgetter(2))
    graph = property(itemgetter(3))

    def __str__(self):
        return _nt_line(*self)


def q_as_t(quad):
    return Triple(quad.subject, quad.predicate, quad.object)


def t_as_q(graph_name, triple):
    return Quad(triple.subject, triple.predicate, triple.object, graph_name)


class Literal(tuple):
    """An RDF literal with a value, language, datatype and base direction.

    Literals represent values such as numbers, dates and strings in RDF data. A
    Literal is comprised of four attributes:

    * a lexical representation of the nominalValue
    * an optional language represented by a string token
    * a datatype specified by a NamedNode
    * an optional base direction, ``"ltr"`` or ``"rtl"``

    Literals representing plain text in a natural language may have a language
    attribute specified by a text string token, as specified in [BCP47],
    normalized to lowercase (e.g., 'en', 'fr', 'en-gb').

    Every literal has a datatype (RDF 1.1 Concepts 3.3), which is filled in on
    construction when the caller leaves it out: ``xsd:string`` for a simple
    literal and ``rdf:langString`` for a language-tagged string. Two literals
    are the same term exactly when their lexical form, datatype, language and
    direction all compare equal, so ``Literal("v")`` and
    ``Literal("v", datatype=XSD_STRING)`` are one term.

    A language-tagged string may also carry a base direction (RDF 1.2
    Concepts 3.3), normalized to lowercase. Its datatype is then
    ``rdf:dirLangString``, and it is a different term from the same string
    without a direction. A direction needs a language.

    To build many literals in one language and direction, bind them with
    :func:`functools.partial`::

        from functools import partial
        he_rtl = partial(Literal, language="he", direction="rtl")
        he_rtl("שלום")
    """

    __slots__ = ()

    _fields = ("value", "language", "datatype", "direction")

    types = {
        int: lambda v: (str(v), XSD("integer")),
        datetime.datetime: lambda v: (v.isoformat(), XSD("dateTime")),
    }

    def __new__(_cls, value, language=None, datatype=None, direction=None):
        """Create a literal and infer any omitted datatype.

        Convert a non-string value to its lexical form and use its XSD
        datatype unless one was supplied. Treat an empty tag as no language.
        """
        if not isinstance(value, str):
            value, auto_datatype = _cls.types[type(value)](value)
            if not datatype:
                datatype = auto_datatype
        if direction is not None:
            # RDF 1.2 Concepts: the base direction is "ltr" or "rtl", and
            # like a language tag it is compared case-insensitively.
            direction = direction.lower()
            if direction not in ("ltr", "rtl"):
                raise ValueError(
                    "Literal direction must be 'ltr' or 'rtl', not %r" % direction
                )
        if not language:
            # An empty tag is no tag: rdf:langString needs a non-empty one.
            language = None
        if language is not None:
            # RDF Concepts: language tags compare case-insensitively and
            # their value space is lowercase, so "EN" and "en" must be the
            # same term.
            language = language.lower()
            # RDF 1.1 Concepts 3.3: a language-tagged string always has the
            # datatype rdf:langString, and no other datatype may join a
            # language. RDF 1.2 gives one with a direction the datatype
            # rdf:dirLangString instead.
            implied = RDF_LANGSTRING if direction is None else RDF_DIRLANGSTRING
            if datatype and datatype != implied:
                raise ValueError("Literals may not have both a datatype and a language")
            datatype = implied
        elif direction is not None:
            raise ValueError("Literals with a direction must have a language")
        elif not datatype:
            # A simple literal is syntactic sugar for one typed xsd:string.
            datatype = XSD_STRING
        elif datatype == RDF_LANGSTRING:
            raise ValueError("rdf:langString literals must have a language")
        elif datatype == RDF_DIRLANGSTRING:
            raise ValueError(
                "rdf:dirLangString literals must have a language and a direction"
            )
        return tuple.__new__(_cls, (value, language, datatype, direction))

    @classmethod
    def _make(cls, iterable, new=None, len=len):
        """Make a new Literal object from a sequence or iterable."""
        fields = tuple(iterable)
        # Three fields is the RDF 1.1 shape, without a direction.
        if len(fields) not in (3, 4):
            raise TypeError("Expected 3 or 4 arguments, got %d" % len(fields))
        return cls(*fields)

    def __repr__(self):
        return "Literal(value=%r, language=%r, datatype=%r, direction=%r)" % self

    def _asdict(t):
        """Return a dictionary mapping field names to values."""
        return {
            "value": t[0],
            "language": t[1],
            "datatype": t[2],
            "direction": t[3],
        }

    def _replace(_self, **kwds):
        """Return a new Literal with the specified fields replaced."""
        implicit = (XSD_STRING, RDF_LANGSTRING, RDF_DIRLANGSTRING)
        if "language" in kwds and "datatype" not in kwds:
            # The datatypes of a simple literal and of a language-tagged
            # string are implied by the language, so changing the language
            # re-derives the datatype instead of carrying the old implicit
            # one forward into a literal that could not hold it.
            if _self.datatype in implicit:
                kwds["datatype"] = None
            # A direction cannot outlive the language it qualifies, so
            # dropping the language drops the direction with it.
            if not kwds["language"] and "direction" not in kwds:
                kwds["direction"] = None
        if "direction" in kwds and "datatype" not in kwds:
            # The direction alone decides between rdf:langString and
            # rdf:dirLangString, so the datatype is re-derived here too.
            if _self.datatype in implicit:
                kwds["datatype"] = None
        result = _self._make(
            map(kwds.pop, ("value", "language", "datatype", "direction"), _self)
        )
        if kwds:
            raise ValueError("Got unexpected field names: %r" % kwds.keys())
        return result

    def __getnewargs__(self):
        return tuple(self)

    value = property(itemgetter(0))
    language = property(itemgetter(1))
    datatype = property(itemgetter(2))
    direction = property(itemgetter(3))

    interfaceName = "Literal"

    def __str__(self):
        return str(self.value)

    def toNT(self):
        """Return the literal written as N-Triples."""
        quoted = '"' + nt_escape(self.value) + '"'
        if self.language:
            # A language-tagged string is written with its tag alone; its
            # rdf:langString datatype is implicit.
            validate_language(self.language)
            if self.direction:
                return f"{quoted}@{self.language}--{self.direction}"
            return f"{quoted}@{self.language}"
        elif self.datatype != XSD_STRING:
            return f"{quoted}^^{self.datatype.toNT()}"
        else:
            # Canonical N-Triples writes a simple literal without its
            # implicit xsd:string datatype.
            return quoted


class NamedNode(str):
    """A node identified by an IRI."""

    interfaceName = "NamedNode"

    @property
    def value(self):
        return self

    def __repr__(self):
        return f"NamedNode({self.toNT()})"

    def __str__(self):
        return self.value

    def toNT(self):
        """Return the IRI written as N-Triples."""
        return f"<{iri_escape(self.value)}>"


class Prefix(NamedNode):
    """Node that when called returns the argument concatenated with self."""

    def __call__(self, name):
        return NamedNode(self + name)


XSD = Prefix("http://www.w3.org/2001/XMLSchema#")
XSD_STRING = XSD("string")
RDF = Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
RDF_LANGSTRING = RDF("langString")
RDF_DIRLANGSTRING = RDF("dirLangString")


class BlankNode:
    """A reference to an unnamed resource (one for which an IRI is not known).

    A BlankNode may be used in a Triple as a unique reference to that unnamed
    resource.

    BlankNodes are stringified by prepending "_:" to a unique value, for
    instance _:b142 or _:me, this stringified form is referred to as a
    "blank node identifier".
    """

    interfaceName = "BlankNode"

    _labels = itertools.count()

    def __init__(self):
        self._value = "b" + str(next(BlankNode._labels))

    @property
    def value(self):
        return self._value

    def __repr__(self):
        return "BlankNode()"

    def __str__(self):
        return "_:" + self.value

    def toNT(self):
        return str(self)


class _MappedTerms(dict):
    """Cache `fn` of the term for each term id.

    The cache is filled on first use, so a whole-graph read calls `fn` once
    per distinct term.
    """

    __slots__ = ("fn", "terms")

    def __init__(self, fn, terms):
        self.fn = fn
        self.terms = terms

    def __missing__(self, term_id):
        mapped = self[term_id] = self.fn(self.terms[term_id])
        return mapped


def _check_triple_term_bound(triple):
    """Reject wildcards inside a triple term, including nested objects."""
    for term in triple:
        if term is None:
            raise ValueError("a triple term in a pattern must be fully bound")
    if isinstance(triple.object, Triple):
        _check_triple_term_bound(triple.object)


def _pattern_ids(dictionary, subject, predicate, object):
    """Return the ids of a match pattern, keeping None as the wildcard.

    Return None if a bound term is unknown and so nothing can match.
    """
    # Validated before any lookup so a bad pattern raises whatever the
    # graph happens to contain.
    for term in (subject, predicate, object):
        if isinstance(term, Triple):
            _check_triple_term_bound(term)
    return dictionary.pattern_ids(subject, predicate, object)


# The generators below hold no lock and only turn ids into terms. Each read
# does its setup while locked or frozen and hands one of them
# what it captured, so a read made before a change answers as of the call
# or raises, however late it is first consumed.


def _triples(terms, ids):
    for s, p, o in ids:
        yield _new_triple(Triple, (terms[s], terms[p], terms[o]))


def _mapped_triples(mapped, ids, index, version):
    for s, p, o in ids:
        triple = mapped[s], mapped[p], mapped[o]
        # Mapping calls the caller's function, which may change the graph
        # after the index checked this triple.
        if version is not None:
            index.check(version)
        yield triple


def _column_terms(terms, ids, column):
    for spo in ids:
        yield terms[spo[column]]


def _predicate_object_terms(terms, ids):
    for _, p, o in ids:
        yield terms[p], terms[o]


def _subject_predicate_terms(terms, ids):
    for s, p, _ in ids:
        yield terms[s], terms[p]


_FROZEN = nullcontext()


class _StoreState:
    """Keep the lock and dataset size shared by every handle to a store."""

    __slots__ = ("lock", "quad_count")

    def __init__(self, quad_count=0, frozen=False):
        self.lock = _FROZEN if frozen else threading.Lock()
        self.quad_count = quad_count

    @property
    def frozen(self):
        return self.lock is _FROZEN

    def require_writable(self):
        # A writer may have waited on the old lock while freeze completed.
        if self.lock is _FROZEN:
            raise TypeError("cannot modify a frozen graph or dataset")

    def freeze(self, indexes):
        # Publish only after every view can read without merging pending adds.
        for index in indexes:
            index.flush()
        self.lock = _FROZEN

    def __reduce__(self):
        return type(self), (self.quad_count, self.lock is _FROZEN)

    def __deepcopy__(self, memo):
        return type(self)(self.quad_count)


class Graph:
    """Hold a set of one or more `Triple`.

    Implements the Python set/sequence API for `in`, `for`, and `len`.

    Terms are stored once in a `TermDictionary` and triples as id triples in
    a `TripleIndex`, so the graph keeps no `Triple` objects: reads build
    fresh ones from the graph's own term instances.

    Mutable graphs hold a lock while making a change or starting a read.
    Frozen graphs read without the store lock.

    A shallow copy shares edits. Use deepcopy for an independent graph.
    Keep the graph unchanged while deep-copying or pickling it.
    """

    # A read turns ids into terms without the lock, through the
    # dictionary's `terms` list as it was when the read started. The index
    # yields only ids it has checked against its version, so they belong to
    # a triple present when the read started, and were live then. Such an id
    # is never cleared or reused in that list: compaction gives the
    # dictionary a new list, and only ids free before the read started are
    # reused in place. So the read names its triple correctly even when
    # another thread removes it, compacts and reuses its ids between the
    # index's check and the lookup.

    def __init__(self, graph_uri=None):
        if graph_uri is not None and not isinstance(graph_uri, NamedNode):
            graph_uri = NamedNode(graph_uri)
        self._uri = graph_uri
        self._dictionary = TermDictionary()
        # Whoever owns the dictionary decides when to compact it. A
        # standalone graph is its own owner, held as None rather than a
        # reference to itself so the graph is freed without the cycle
        # collector.
        self._owner = None
        # Guards the dictionary and the index. Whoever owns the dictionary
        # owns the lock: a dataset's views share the dataset's. No method
        # takes it while holding it, so it need not be reentrant.
        self._state = _StoreState()
        self._index = TripleIndex(store=self._state)
        self._actions = set()

    @property
    def _lock(self):
        return self._state.lock

    @property
    def frozen(self):
        """Return whether the graph's store is permanently read-only."""
        return self._lock is _FROZEN

    def freeze(self):
        """Make this standalone graph read-only in place and return it.

        For a dataset view, freeze the owning dataset instead. Use
        ``copy.deepcopy(graph)`` for an independent mutable copy.
        """
        with self._lock:
            self._check_index()
            if not self.frozen:
                if self._owner is not None:
                    raise TypeError("freeze the owning dataset with dataset.freeze()")
                self._state.freeze((self._index,))
        return self

    @classmethod
    def _view(cls, uri, dictionary, index, owner):
        """Return a graph over a dictionary and index that `owner` holds.

        The owner compacts them, as a dataset does for each of its graphs.
        """
        graph = cls.__new__(cls)
        graph._uri = uri
        graph._dictionary = dictionary
        graph._index = index
        graph._owner = owner
        graph._state = owner._state
        graph._actions = set()
        return graph

    @property
    def uri(self):
        """URI name of the graph, if it has been given a name."""
        return self._uri

    def addAction(self, action):
        with self._lock:
            self._state.require_writable()
            self._actions.add(action)
        return self

    def add(self, triple):
        """Add the triple and return this graph."""
        with self._lock:
            # First, so a view of a removed graph raises whatever the
            # triple, and interns nothing into its dataset's dictionary.
            self._check_index()
            self._state.require_writable()
            if not isinstance(triple, tuple) or len(triple) != 3:
                raise TypeError(GRAPH_HOLDS_TRIPLES)
            s, p, o = triple
            intern = self._dictionary.intern
            owner = self._owner
            if owner is None:
                self._index.add(intern(s), intern(p), intern(o))
            elif self._index.add(intern(s), intern(p), intern(o)):
                owner._quad_count += 1
        return self

    def remove(self, triple):
        """Remove the triple and return this graph."""
        with self._lock:
            self._check_index()
            self._state.require_writable()
            if not isinstance(triple, tuple) or len(triple) != 3:
                raise TypeError(GRAPH_HOLDS_TRIPLES)
            ids = self._ids(triple)
            if ids is None:
                raise KeyError(triple)
            self._index.remove(*ids)
            self._count_quads(-1)
            self._compact()
        return self

    def match(self, subject=None, predicate=None, object=None):
        """Return a new sequence of the triples matching the given arguments.

        That is, for each triple in this graph, it is included in the output
        graph, if:

        * calling triple.subject.equals with the specified subject as an
          argument returns true, or the subject argument is null, AND

        * calling triple.property.equals with the specified property as an
          argument returns true, or the property argument is null, AND

        * calling triple.object.equals with the specified object as an argument
          returns true, or the object argument is null

        This method implements AND functionality, so only triples matching all
        of the given non-null arguments will be included in the result.

        A pattern with a bound term yields in term-id order, the order the
        graph first saw its terms; an unbound pattern yields in insertion
        order.
        """
        if subject is None and predicate is None and object is None:
            return iter(self)
        with self._lock:
            pattern = _pattern_ids(self._dictionary, subject, predicate, object)
            if pattern is None:
                self._check_index()
                return iter(())
            terms = self._dictionary.terms
            if None not in pattern:
                # A membership test made now rather than the index's
                # version-checked generator, so the caller may remove the
                # one match while the result is still open.
                if pattern not in self._index:
                    return iter(())
                s, p, o = pattern
                return iter((_new_triple(Triple, (terms[s], terms[p], terms[o])),))
            ids = self._index.match(*pattern)
        return _triples(terms, ids)

    def removeMatches(self, subject=None, predicate=None, object=None):
        """Remove those triples in the current graph which match the arguments.

        An argument of None matches any term, as in match(), so calling with
        no arguments removes every triple.
        """
        with self._lock:
            self._state.require_writable()
            pattern = _pattern_ids(self._dictionary, subject, predicate, object)
            if pattern is None:
                self._check_index()
                return self
            # Collected first: removing ends any generator over the index.
            doomed = list(self._index.match(*pattern))
            if doomed:
                self._index.remove_many(doomed)
                self._count_quads(-len(doomed))
                self._compact()
        return self

    def addAll(self, graph_or_triples):
        """Import the graph or set of triples in to this graph.

        This method returns the graph instance it was called on.

        The triples are added in batches, each in one hold of the lock, so
        another thread may see some batches before the rest. The source is
        read between batches, never under the lock. It must not be a read
        of this graph, or of its dataset, that the added triples change: a
        read ends with RuntimeError when its graph changes, and addAll
        raises that after adding what it had read. Re-adding a graph's own
        triples changes nothing, so ``graph.addAll(graph)`` works.

        If a rule reads this graph to infer new triples, collect the pass
        before adding it with ``graph.addAll(tuple(infer(graph)))``.
        """
        # Checked even for an empty source, which never reaches the index.
        with self._lock:
            self._check_index()
            self._state.require_writable()
        if type(graph_or_triples) is Graph:
            graph_or_triples = graph_or_triples._term_rows()
        _add_in_batches(graph_or_triples, self._lock, self._add_batch)
        return self

    def _add_batch(self, triples):
        """Add `triples`; the caller holds the lock."""
        self._state.require_writable()
        owner = self._owner
        if owner is not None:
            self._check_index()
        intern = self._dictionary.intern
        add = self._index.add
        added = 0
        try:
            for triple in triples:
                if not isinstance(triple, tuple) or len(triple) != 3:
                    raise TypeError(GRAPH_HOLDS_TRIPLES)
                s, p, o = triple
                if add(intern(s), intern(p), intern(o)):
                    added += 1
        finally:
            if added and owner is not None:
                owner._quad_count += added

    def merge(self, graph):
        """Return a new Graph which is a concatenation of this graph and the argument.

        The argument is the graph to concatenate with this one.
        """
        return Graph().addAll(graph).addAll(self)

    def __contains__(self, item):
        with self._lock:
            # First, so a view of a removed graph raises even for an item
            # answered without reaching the index.
            self._check_index()
            if not isinstance(item, tuple) or len(item) != 3:
                return False
            try:
                ids = self._ids(item)
            except TypeError:
                # An unhashable term, which no graph holds.
                return False
            return ids is not None and ids in self._index

    def __len__(self):
        with self._lock:
            return len(self._index)

    def __iter__(self):
        return self._term_rows(Triple)

    def _term_rows(self, row_type=tuple):
        """Read in insertion order, using plain tuples for internal consumers."""
        with self._lock:
            return self._index.triples(self._dictionary.terms, row_type)

    def toArray(self):
        """Return the triples in this graph as a frozenset."""
        return frozenset(self)

    def mapped_triples(self, fn):
        """Yield ``(fn(subject), fn(predicate), fn(object))`` for each triple.

        The triples come in the order iterating the graph yields them, and
        RuntimeError is raised, as that does, if the graph changes meanwhile.

        This builds no `Triple`, and calls `fn` once per distinct term
        rather than once per position, so it is the fast path for reading a
        whole graph through a function of its terms.
        """
        with self._lock:
            mapped = _MappedTerms(fn, self._dictionary.terms)
            index = self._index
            ids = iter(index)
            version = index.read_version
        return _mapped_triples(mapped, ids, index, version)

    def object_counts(self):
        """Return a `collections.Counter` of the triples of each object.

        Each object maps to the number of triples it is the object of, equal
        to counting the objects while iterating the graph. The index already
        holds each object's triples together, so this reads their number
        without visiting them.
        """
        with self._lock:
            terms = self._dictionary.terms
            return collections.Counter(
                {terms[o]: n for o, n in self._index.object_counts().items()}
            )

    def subjects(self, predicate=None, object=None):
        """Return the subjects of the graph, or of the triples that match.

        With no arguments, return a list of the distinct subjects in the
        graph, in term-id order.

        Otherwise yields the subject of each triple matching the predicate
        and object given, in the order :meth:`match` yields the triples.
        This builds no `Triple`, so it is cheaper than reading the subjects
        out of :meth:`match`.
        """
        if predicate is None and object is None:
            with self._lock:
                terms = self._dictionary.terms
                return [terms[i] for i in self._index.subjects()]
        return self._matching_terms(0, None, predicate, object)

    def predicates(self, subject=None, object=None):
        """Return the predicates of the graph, or of the triples that match.

        With no arguments, return a list of the distinct predicates in the
        graph, in term-id order.

        Otherwise yields the predicate of each triple matching the subject
        and object given, in the order :meth:`match` yields the triples.
        This builds no `Triple`, so it is cheaper than reading the
        predicates out of :meth:`match`.
        """
        if subject is None and object is None:
            with self._lock:
                terms = self._dictionary.terms
                return [terms[i] for i in self._index.predicates()]
        return self._matching_terms(1, subject, None, object)

    def objects(self, subject=None, predicate=None):
        """Return the objects of the graph, or of the triples that match.

        With no arguments, return a list of the distinct objects in the
        graph, in term-id order.

        Otherwise yields the object of each triple matching the subject and
        predicate given, in the order :meth:`match` yields the triples.
        This builds no `Triple`, so it is the fast path for reading the
        values of one subject's property.
        """
        if subject is None and predicate is None:
            with self._lock:
                terms = self._dictionary.terms
                return [terms[i] for i in self._index.objects()]
        return self._matching_terms(2, subject, predicate, None)

    def predicate_objects(self, subject):
        """Yield (predicate, object) for each triple of `subject`.

        The pairs come in the order ``match(subject)`` yields the triples.
        This builds no `Triple`, so it is the fast path for reading all of one
        subject's properties.
        """
        return self._matching_terms(None, subject, None, None)

    def _subject_predicates(self, object):
        """Read incoming links in object-match order."""
        return self._matching_terms(None, None, None, object)

    def _matching_terms(self, column, subject, predicate, object):
        """Select one column, or both unbound columns for a pair lookup."""
        lock = self._state.lock
        if lock is _FROZEN:
            return self._project(column, subject, predicate, object)
        with lock:
            return self._project(column, subject, predicate, object)

    def _project(self, column, subject, predicate, object):
        """Capture a term read while the store is locked or frozen."""
        if column is None and subject is None and object is None:
            self._check_index()
            raise TypeError("predicate_objects needs a subject")
        pattern = _pattern_ids(self._dictionary, subject, predicate, object)
        if pattern is None:
            self._check_index()
            return iter(())
        terms = self._dictionary.terms
        ids = self._index.match(*pattern)
        if column is not None:
            return _column_terms(terms, ids, column)
        if subject is None:
            return _subject_predicate_terms(terms, ids)
        return _predicate_object_terms(terms, ids)

    def _ids(self, triple):
        """Return the id triple of `triple`, or None if a term is unknown."""
        lookup = self._dictionary.lookup
        s, p, o = triple
        ids = (lookup(s), lookup(p), lookup(o))
        return None if None in ids else ids

    # The methods below expect the caller to hold the lock.

    def _check_index(self):
        """Raise RuntimeError if this views a graph its dataset has removed.

        A read that finds an unknown term answers without touching the index,
        so it calls this to fail as every other read does.
        """
        len(self._index)

    def _count_quads(self, added):
        """Tell the owning dataset, if any, that this graph changed in size.

        The graph changed by `added` triples (negative for removes), so the
        dataset's count of quads stays right. Its dataset-wide generators need
        no telling: the index moved the dataset's change counter before
        changing.
        """
        owner = self._owner
        if owner is not None:
            owner._quad_count += added

    def _compact(self):
        """Let the dictionary's owner compact it after a remove."""
        owner = self._owner
        if owner is None:
            self._maybe_compact()
        else:
            owner._maybe_compact()

    def _maybe_compact(self):
        # A triple refers to at most 3 terms, so past 6 terms per triple at
        # least half the dictionary is dead.
        dictionary = self._dictionary
        index = self._index
        if len(dictionary) > 6 * len(index):
            dictionary.compact(index.ids())


class Dataset:
    """Hold a default graph plus named graphs, which may share blank nodes.

    Every graph's terms, and the graph names, are interned in one
    `TermDictionary`, so a term is one id across the whole dataset. Each
    graph is its own `TripleIndex`, keyed by the id of its name; the default
    graph is keyed by None and always exists. A named graph exists from when
    it is first added until `remove_graph`, holding triples or not.

    The mutable dataset and its views share one lock. Freezing the
    dataset makes all views read-only and removes the need for that lock.

    A shallow copy shares edits, including changes through graph views.
    Use deepcopy for an independent dataset. Keep the dataset unchanged
    while deep-copying or pickling it.
    """

    def __init__(self):
        self._state = _StoreState()
        self._dictionary = TermDictionary()
        # Moved before every change to any graph, through the dataset or
        # a view: every graph's index shares it and moves it before each
        # change it makes, and the dataset moves it before creating a
        # graph or compacting the dictionary. An index only notices
        # changes to itself, so a generator walking every graph checks
        # this too: a change to another graph can compact the dictionary
        # and hand a freed id to a new term. Moving it before, not after,
        # means a read stepped part way through a change, as another
        # thread may, never sees it as no change.
        self._changes = ChangeCounter()
        self._graphs = {None: TripleIndex(self._changes, store=self._state)}

    @property
    def _lock(self):
        return self._state.lock

    @property
    def frozen(self):
        """Return whether this dataset and all its views are read-only."""
        return self._lock is _FROZEN

    def freeze(self):
        """Make the dataset and its graph views read-only in place and return it.

        Freezing is permanent. Use ``copy.deepcopy(dataset)`` to edit a copy.
        """
        with self._lock:
            if not self.frozen:
                self._state.freeze(self._graphs.values())
        return self

    @property
    def _quad_count(self):
        # Share the running total so compaction after a remove never
        # needs to sum the sizes of thousands of named graphs.
        return self._state.quad_count

    @_quad_count.setter
    def _quad_count(self, value):
        self._state.quad_count = value

    def add(self, quad):
        if not isinstance(quad, tuple) or len(quad) != 4:
            raise TypeError(DATASET_HOLDS_QUADS)
        s, p, o, graph = quad
        with self._lock:
            self._state.require_writable()
            intern = self._dictionary.intern
            # Terms first: one that cannot be interned must fail before
            # the quad's graph is created, or it leaves an empty graph.
            ids = intern(s), intern(p), intern(o)
            if self._index_for_add(graph).add(*ids):
                self._quad_count += 1

    def remove(self, quad):
        """Remove a quad, raising KeyError if the dataset lacks it."""
        if not isinstance(quad, tuple) or len(quad) != 4:
            raise TypeError(DATASET_HOLDS_QUADS)
        with self._lock:
            self._state.require_writable()
            found = self._quad_ids(quad)
            if found is None:
                raise KeyError(quad)
            index, ids = found
            try:
                index.remove(*ids)
            except KeyError:
                raise KeyError(quad) from None
            self._quad_count -= 1
            self._maybe_compact()

    def add_graph(self, graph, named=None):
        """Copy the triples of `graph` into the graph called `named`.

        The name is `graph.uri` if `named` is None. The graph is created if it
        is new. The dataset keeps its own copy: later edits to `graph` do not
        reach it.
        """
        self._state.require_writable()
        name = named if named is not None else graph.uri
        if name is None:
            raise ValueError("Graph must be named")
        # Read before taking the lock: `graph` may be a view of this
        # dataset, whose reads take the same lock.
        triples = list(graph._term_rows() if type(graph) is Graph else graph)
        with self._lock:
            self._state.require_writable()
            intern = self._dictionary.intern
            # Interned before the graph is created, as in `add`.
            ids = [(intern(s), intern(p), intern(o)) for s, p, o in triples]
            add = self._index_for_add(name).add
            for spo in ids:
                if add(*spo):
                    self._quad_count += 1

    def remove_graph(self, graph_or_uri):
        """Remove a named graph, given it or its name.

        Views of it from `graphs` raise RuntimeError from then on.
        """
        name = graph_or_uri.uri if isinstance(graph_or_uri, Graph) else graph_or_uri
        with self._lock:
            self._state.require_writable()
            if name is None:
                raise ValueError("the default graph cannot be removed")
            name_id = self._dictionary.lookup(name)
            if name_id is None or name_id not in self._graphs:
                raise KeyError(name)
            index = self._graphs[name_id]
            count = len(index)
            # Detached before the graph leaves the dataset: detaching moves
            # the change counter, which must move before any change.
            index.detach()
            del self._graphs[name_id]
            self._quad_count -= count
            self._maybe_compact()

    @property
    def graphs(self):
        """Return a list of `Graph` views of the dataset's graphs.

        The default graph comes first. Editing a view edits the dataset.
        """
        with self._lock:
            terms = self._dictionary.terms
            return [
                Graph._view(
                    None if name_id is None else terms[name_id],
                    self._dictionary,
                    index,
                    self,
                )
                for name_id, index in self._graphs.items()
            ]

    def match(self, subject=None, predicate=None, object=None, graph=None):
        """Yield the quads matching a pattern, None being a wildcard.

        A `graph` of None matches every graph, the default graph first; the
        default graph's quads have `graph` None. When `graph` is given, a
        named graph the dataset does not have yields nothing. Matching every
        graph with a term unbound raises RuntimeError, as iterating the
        dataset does, if any graph changes while the generator is open.
        """
        with self._lock:
            pattern = _pattern_ids(self._dictionary, subject, predicate, object)
            if pattern is None:
                return iter(())
            terms = self._dictionary.terms
            if None not in pattern:
                # Membership tests made now, as in Graph.match, so the
                # caller may remove a match while the result is open. The
                # quads are built now too: a remove can compact the
                # dictionary and later adds reuse the freed ids, so the
                # pattern's ids are only good until then.
                triple = tuple(terms[i] for i in pattern)
                return iter(
                    [
                        _new_triple(Quad, (*triple, name))
                        for name, index in self._indexes(graph)
                        if pattern in index
                    ]
                )
            # Each graph's read starts here, under the lock. One graph's
            # index stops its own walk; a walk of every graph also stops on
            # the dataset's version if any graph changes.
            parts = [
                (name, index.match(*pattern)) for name, index in self._indexes(graph)
            ]
            version = (
                self._changes.version if graph is None and not self.frozen else None
            )
        return self._quads(terms, parts, version)

    def removeMatches(self, subject=None, predicate=None, object=None, graph=None):
        """Remove all quads that match the given pattern."""
        with self._lock:
            self._state.require_writable()
            pattern = _pattern_ids(self._dictionary, subject, predicate, object)
            if pattern is not None:
                removed = False
                for _, index in self._indexes(graph):
                    # Collected first: removing ends any generator over the
                    # index.
                    doomed = list(index.match(*pattern))
                    if doomed:
                        removed = True
                        index.remove_many(doomed)
                        self._quad_count -= len(doomed)
                if removed:
                    self._maybe_compact()
        return self

    def addAll(self, dataset_or_quads):
        """Import the quads of a dataset or iterable of quads in to this dataset.

        This method returns the dataset it was called on.

        As with `Graph.addAll`, the quads are added in batches, each in one
        hold of the lock, and the source is read between batches; it must
        not be a read of this dataset that the added quads change.
        Collect inferred quads first with ``dataset.addAll(tuple(infer(dataset)))``.
        """
        self._state.require_writable()
        if type(dataset_or_quads) is Dataset:
            dataset_or_quads = dataset_or_quads._term_rows()
        _add_in_batches(dataset_or_quads, self._lock, self._add_batch)
        return self

    def _add_batch(self, quads):
        """Add `quads`; the caller holds the lock."""
        self._state.require_writable()
        intern = self._dictionary.intern
        for quad in quads:
            if not isinstance(quad, tuple) or len(quad) != 4:
                raise TypeError(DATASET_HOLDS_QUADS)
            s, p, o, graph = quad
            # Terms before the graph, as in `add`.
            ids = intern(s), intern(p), intern(o)
            if self._index_for_add(graph).add(*ids):
                self._quad_count += 1

    def __len__(self):
        with self._lock:
            return self._quad_count

    def __contains__(self, item):
        """Look a `Quad` up in its graph and a `Triple` in the default graph."""
        if not isinstance(item, tuple):
            return False
        if len(item) == 3:
            item = (*item, None)
        elif len(item) != 4:
            return False
        with self._lock:
            try:
                found = self._quad_ids(item)
            except TypeError:
                # An unhashable term, which no dataset holds.
                return False
            return found is not None and found[1] in found[0]

    def __iter__(self):
        return self._term_rows(Quad)

    def _term_rows(self, row_type=tuple):
        """Read in dataset order, using plain tuples for internal consumers."""
        with self._lock:
            terms = self._dictionary.terms
            parts = [(name, iter(index)) for name, index in self._indexes(None)]
            version = None if self.frozen else self._changes.version
        return self._quads(terms, parts, version, row_type)

    def _quads(self, terms, parts, version, row_type=Quad):
        """Yield the quads of `parts`, pairs of a graph name and its index's ids.

        Unless `version` is None, raise once the dataset's version is no
        longer `version`.
        """
        # Checked after building each quad and before yielding it, as the
        # index checks after each fetch, and once more after the last, so
        # a read stepped after any graph's change has been counted neither
        # yields nor finishes.
        changes = self._changes
        for name, ids in parts:
            for s, p, o in ids:
                quad = _new_triple(row_type, (terms[s], terms[p], terms[o], name))
                if version is not None and changes.version != version:
                    raise RuntimeError(_DATASET_CHANGED)
                yield quad
        if version is not None and changes.version != version:
            raise RuntimeError(_DATASET_CHANGED)

    def toArray(self):
        return frozenset(self)

    def mapped_quads(self, fn):
        """Yield ``(fn(subject), fn(predicate), fn(object), fn(graph))`` per quad.

        The quads come in the order iterating the dataset yields them, and
        RuntimeError is raised, as that does, if the dataset changes
        meanwhile. The graph position is None for the default graph, for
        which `fn` is not called.

        This builds no `Quad`, and calls `fn` once per distinct term across
        the whole dataset, graph names included, so it is the fast path for
        reading a whole dataset through a function of its terms.
        """
        with self._lock:
            mapped = _MappedTerms(fn, self._dictionary.terms)
            # An empty graph yields nothing, so its name is not mapped.
            parts = [
                (name_id, iter(index))
                for name_id, index in self._graphs.items()
                if len(index)
            ]
            version = None if self.frozen else self._changes.version
        return self._mapped_quads(mapped, parts, version)

    def _mapped_quads(self, mapped, parts, version):
        """Do what `_quads` does, yielding mapped terms for `mapped_quads`.

        The check follows the mapping, since the caller's function may change
        the dataset; every change to any graph changes the dataset's version,
        so it covers the index being walked too.
        """
        changes = self._changes
        for name_id, ids in parts:
            name = None if name_id is None else mapped[name_id]
            for s, p, o in ids:
                quad = mapped[s], mapped[p], mapped[o], name
                if version is not None and changes.version != version:
                    raise RuntimeError(_DATASET_CHANGED)
                yield quad
        if version is not None and changes.version != version:
            raise RuntimeError(_DATASET_CHANGED)

    # The methods below expect the caller to hold the lock.

    def _index_for_add(self, name):
        """Return the index of the graph called `name`, creating it if new."""
        if name is None:
            return self._graphs[None]
        name_id = self._dictionary.intern(name)
        index = self._graphs.get(name_id)
        if index is None:
            self._changes.version += 1
            index = self._graphs[name_id] = TripleIndex(
                self._changes, store=self._state
            )
        return index

    def _indexes(self, graph):
        """Return (name, index) for the graph called `graph`.

        Return every graph's if `graph` is None. Never creates a graph.
        """
        if graph is None:
            terms = self._dictionary.terms
            for name_id, index in self._graphs.items():
                yield (None if name_id is None else terms[name_id]), index
            return
        name_id = self._dictionary.lookup(graph)
        index = self._graphs.get(name_id) if name_id is not None else None
        if index is not None:
            yield self._dictionary.terms[name_id], index

    def _quad_ids(self, quad):
        """Return (index, id triple) of `quad`.

        Return None if its graph does not exist or one of its terms is
        unknown.
        """
        s, p, o, graph = quad
        lookup = self._dictionary.lookup
        if graph is None:
            index = self._graphs[None]
        else:
            name_id = lookup(graph)
            if name_id is None:
                return None
            index = self._graphs.get(name_id)
            if index is None:
                return None
        ids = (lookup(s), lookup(p), lookup(o))
        return None if None in ids else (index, ids)

    def _maybe_compact(self):
        # As Graph._maybe_compact, counting quads across every graph, plus
        # one live term per graph name.
        dictionary = self._dictionary
        names = len(self._graphs) - 1
        if len(dictionary) > 6 * self._quad_count + names:
            live = {name_id for name_id in self._graphs if name_id is not None}
            for index in self._graphs.values():
                live.update(index.ids())
            self._changes.version += 1
            dictionary.compact(live)


# RDF Enviroment Interfaces


class UnknownSchemeWarning(UserWarning):
    """An undeclared prefix was interpreted as an unregistered URI scheme."""


_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep


def _stacklevel_outside_package():
    """Return the warning stack level for the first caller outside pymantic.

    A name can reach PrefixMap.resolve through Profile, Resource or
    MetaResource. Walk past those frames to identify the caller.
    """
    frame = inspect.currentframe()
    if frame is None:  # Interpreters without frame support.
        return 2
    frame = frame.f_back.f_back  # Skip this function and its caller.
    level = 2
    while frame is not None and frame.f_code.co_filename.startswith(_PACKAGE_DIR):
        frame = frame.f_back
        level += 1
    return level


class PrefixMap(collections.OrderedDict):
    """A map of prefixes to IRIs.

    Provides methods to turn one into the other.

    Example Usage:

    >>> prefixes = PrefixMap()

    Create a new prefix mapping for the prefix "rdfs"

    >>> prefixes['rdfs'] = "http://www.w3.org/2000/01/rdf-schema#"

    Resolve a prefixed name

    >>> prefixes.resolve("rdfs:label")
    NamedNode(<http://www.w3.org/2000/01/rdf-schema#label>)

    Shrink an IRI to a prefixed name

    >>> prefixes.shrink("http://www.w3.org/2000/01/rdf-schema#label")
    'rdfs:label'

    A value whose prefix isn't declared is taken as an absolute IRI

    >>> prefixes.resolve("urn:isbn:0451450523")
    NamedNode(<urn:isbn:0451450523>)

    Set the default prefix and resolve a name with an empty prefix

    >>> prefixes.setDefault("http://example.org/bob#")
    >>> prefixes.resolve(":me")
    NamedNode(<http://example.org/bob#me>)
    """

    def expand(self, value):
        """Expand a name using declared prefixes, or return None if none apply.

        Return a NamedNode unchanged. Expand a declared prefix such as
        ``rdfs`` in ``rdfs:label`` unless the suffix begins with ``//``.
        For a name without a colon, use the default prefix if set. Otherwise
        a bare prefix name expands to its namespace.
        """
        if isinstance(value, NamedNode):
            return value
        parts = split_compact_iri(value)
        if parts is not None:
            prefix, suffix = parts
            if prefix in self:
                return Prefix(self[prefix])(suffix)
        elif ":" not in value:
            if "" in self:
                return Prefix(self[""])(value)
            if value in self:
                return Prefix(self[value])("")
        return None

    def resolve(self, value):
        """Resolve a name using the JSON-LD compact IRI rule.

        Try :meth:`expand` first. If no prefix applies, accept an absolute
        IRI and issue an UnknownSchemeWarning if its scheme is unregistered.
        Raise ValueError if neither interpretation applies.
        """
        expanded = self.expand(value)
        if expanded is not None:
            return expanded
        prefix, colon, _ = value.partition(":")
        if colon and ABSOLUTE_IRI.match(value):
            if prefix.lower() not in registered_schemes:
                warnings.warn(
                    f"{prefix!r} in {value!r} is neither a declared prefix nor a"
                    " registered URI scheme; resolving it as an absolute IRI",
                    UnknownSchemeWarning,
                    stacklevel=_stacklevel_outside_package(),
                )
            return NamedNode(value)
        raise ValueError(f"Could not resolve {value!r} with prefixes {dict(self)}")

    def shrink(self, iri):
        """Shorten an IRI using the longest matching namespace.

        Return the original IRI if no namespace matches.
        """
        matches = [
            (prefix, namespace)
            for prefix, namespace in self.items()
            if iri.startswith(namespace)
        ]
        if not matches:
            return iri
        prefix, namespace = max(matches, key=lambda match: len(match[1]))
        return prefix + ":" + iri[len(namespace) :]

    def addAll(self, other, override=False):
        if override:
            self.update(other)
        else:
            for key, value in other.items():
                if key not in self:
                    self[key] = value
        return self

    def setDefault(self, iri):
        """Set the namespace for names with an empty prefix, such as ``:me``."""
        self[""] = iri


class TermMap(dict):
    """A map of simple string terms to IRIs.

    Provides methods to turn one into the other.

    Example usage:

    >>> terms = TermMap()

    Create a new term mapping for the term "member"

    >>> terms['member'] = "http://www.w3.org/ns/org#member"

    Resolve a known term to an IRI

    >>> terms.resolve("member")
    'http://www.w3.org/ns/org#member'

    Shrink an IRI for a known term to a term

    >>> terms.shrink("http://www.w3.org/ns/org#member")
    'member'

    Attempt to resolve an unknown term

    >>> terms.resolve("label") is None
    True

    Set the default term vocabulary and then attempt to resolve an unknown term

    >>> terms.setDefault("http://www.w3.org/2000/01/rdf-schema#")
    >>> terms.resolve("label")
    'http://www.w3.org/2000/01/rdf-schema#label'
    """

    def addAll(self, other, override=False):
        if override:
            self.update(other)
        else:
            for key, value in other.items():
                if key not in self:
                    self[key] = value
        return self

    def resolve(self, term):
        """Return the IRI for a valid term for which an IRI is known.

        For example, given "label", return
        "http://www.w3.org/2000/01/rdf-schema#label".

        If no term is known and a default has been set, the IRI is obtained by
        concatenating the default IRI and the term.

        If no term is known and no default is set, return None.
        """
        if hasattr(self, "default"):
            return self.get(term, self.default + term)
        else:
            return self.get(term)

    def setDefault(self, iri):
        """Set the default IRI to be used when a term cannot be resolved.

        The resulting IRI is obtained by concatenating this IRI with the term
        being resolved.
        """
        self.default = iri

    def shrink(self, iri):
        """Return a term for an IRI for which a term is known.

        For example, given "http://www.w3.org/2000/01/rdf-schema#label",
        return "label". If no term is known, return the original IRI.
        """
        for term, v in self.items():
            if v == iri:
                return term
        return iri


class Profile:
    """A collection of prefix and term mappings for resolving names to IRIs."""

    def __init__(self, prefixes=None, terms=None):
        self.prefixes = prefixes or PrefixMap()
        self.terms = terms or TermMap()
        if "rdf" not in self.prefixes:
            self.prefixes["rdf"] = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
        if "xsd" not in self.prefixes:
            self.prefixes["xsd"] = "http://www.w3.org/2001/XMLSchema#"

    def resolve(self, toresolve):
        """Resolve a term or prefixed name to an IRI.

        For values containing a colon, use :meth:`PrefixMap.resolve`, which
        accepts absolute IRIs and raises ValueError for invalid names.
        Otherwise use :meth:`TermMap.resolve`, which returns None for an
        unknown term when no default vocabulary is set.
        """
        if ":" in toresolve:
            return self.prefixes.resolve(toresolve)
        else:
            return self.terms.resolve(toresolve)

    def setDefaultVocabulary(self, iri):
        """Set the default vocabulary for use when resolving unknown terms.

        This is identical to calling the setDefault method on terms.
        """
        self.terms.setDefault(iri)

    def setDefaultPrefix(self, iri):
        """Set the default namespace for names with an empty prefix."""
        self.prefixes.setDefault(iri)

    def setTerm(self, term, iri):
        """Associate an IRI with a term.

        This is identical to calling the set method on terms.
        """
        self.terms[term] = iri

    def setPrefix(self, prefix, iri):
        """Associate an IRI with a prefix.

        This is identical to calling the set method on prefixes.
        """
        self.prefixes[prefix] = iri

    def importProfile(self, profile, override=False):
        """Import the prefixes and terms of another profile into this one.

        This functions the same as calling
        prefixes.addAll(profile.prefixes, override) and
        terms.addAll(profile.terms, override), and allows easy updating and
        merging of different profiles.

        Return the instance on which it was called.
        """
        self.prefixes.addAll(profile.prefixes, override)
        self.terms.addAll(profile.terms, override)
        return self


class RDFEnvironment(Profile):
    """An interface exposing a high level API for working with RDF.

    The RDF Environment exposes this API in a programming environment.
    """

    def createBlankNode(self):
        """Create a new :py:class:`BlankNode`."""
        return BlankNode()

    def createNamedNode(self, value):
        """Create a new :py:class:`NamedNode`."""
        return NamedNode(value)

    def createLiteral(self, value, language=None, datatype=None, direction=None):
        """Create a literal with optional language, datatype and base direction."""
        return Literal(value, language, datatype, direction)

    def createTriple(self, subject, predicate, object):
        """Create a :py:class:`Triple` given a subject, predicate and object."""
        return Triple(subject, predicate, object)

    def createGraph(self, triples=tuple()):
        """Create a new :py:class:`Graph`.

        An optional sequence of :py:class:`Triple` to include within the graph
        may be specified. This allows easy transition between native sequences
        and Graphs and is the counterpart for :py:meth:`Graph.toArray`.
        """
        g = Graph()
        g.addAll(triples)
        return g

    def createAction(self, test, action):
        raise NotImplementedError()

    def createProfile(self, empty=False):
        if empty:
            return Profile()
        else:
            return Profile(self.prefixes, self.terms)

    def createTermMap(self, empty=False):
        if empty:
            return TermMap()
        else:
            return TermMap(self.terms)

    def createPrefixMap(self, empty=False):
        if empty:
            return PrefixMap()
        else:
            return PrefixMap(self.prefixes)

    # Pymantic DataSet Extensions

    def createQuad(self, subject, predicate, object, graph):
        return Quad(subject, predicate, object, graph)

    def createDataset(self, quads=tuple()):
        ds = Dataset()
        ds.addAll(quads)
        return ds
