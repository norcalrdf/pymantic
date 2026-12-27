"""Common classes and functions for modelling an RDF graph with Python objects."""

import logging

from pymantic.primitives import (
    RDF_DIRLANGSTRING,
    RDF_LANGSTRING,
    XSD_STRING,
    BlankNode,
    Graph,
    Literal,
    NamedNode,
    Prefix,
    PrefixMap,
    Profile,
    Triple,
    is_language,
    lang_match,
)
import pymantic.util as util

log = logging.getLogger(__name__)

# The datatypes a literal gets from the way it is written rather than from a
# datatype of its own: a simple literal's xsd:string, a language-tagged
# string's rdf:langString and a directional string's rdf:dirLangString.
IMPLIED_DATATYPES = frozenset((XSD_STRING, RDF_LANGSTRING, RDF_DIRLANGSTRING))


class MetaResource(type):
    """Aggregates Prefix and scalar information."""

    _classes = {}  # Map of RDF classes to Python classes.

    def __new__(cls, name, bases, dct):
        prefixes = PrefixMap()
        scalars = set()
        for base in bases:
            if hasattr(base, "prefixes"):
                prefixes.update(base.prefixes)
            if hasattr(base, "scalars"):
                scalars.update(base.scalars)
        if "prefixes" in dct:
            for prefix in dct["prefixes"]:
                prefixes[prefix] = Prefix(dct["prefixes"][prefix])
        dct["prefixes"] = prefixes
        own_scalars = dct.pop("scalars", ())
        dct["_meta_resource"] = cls

        new_class = type.__new__(cls, name, bases, dct)
        # Resolve scalars the way predicates are resolved, which needs the
        # finished class so prefixes it doesn't declare reach the global
        # profile. Classes that aren't Resources only have their prefixes.
        resolve = getattr(new_class, "resolve", prefixes.resolve)
        scalars.update(resolve(scalar) for scalar in own_scalars)
        new_class.scalars = frozenset(scalars)
        return new_class


def register_class(rdf_type):
    """Register a class for automatic instantiation VIA Resource.classify."""

    def _register_class(python_class):
        MetaResource._classes[python_class.resolve(rdf_type)] = python_class
        python_class.rdf_classes = frozenset((python_class.resolve(rdf_type),))
        return python_class

    return _register_class


class URLRetrievalError(Exception):
    """Raised when retrieving a resource returns a status other than 200 OK."""

    pass


class Resource(metaclass=MetaResource):
    """Context and utility methods for accessing a resource in an RDF graph.

    1) Bind prefixes to namespaces, and refer to them using prefixed names
       when accessing predicates or explicitly resolving names. Store a dictionary
       mapping prefixes to URLs in the 'prefixes' attribute of your subclass.
       The prefixes dictionaries on all parents are merged with this
       dictionary, and those at the bottom are prioritized. The values in the
       dictionaries will automatically be turned into
       :class:`pymantic.primitives.Prefix` objects.

    2) Define predicates as scalars. This asserts that a given predicate on this
       resource will only have zero or one value for a given language or
       data-type, or one reference to another resource. This is done using the
       'scalars' set, which is processed and merged just like prefixes.

    3) Automatically classify certain RDF types as certain Resource subclasses.
       Decorate your class with the pymantic.rdf.register_class decorator, and
       provide it with the corresponding RDF type. Whenever this type is
       encountered when retrieving objects from a predicate it will
       automatically be instantiated as your class rather than a generic Resource.

       RDF allows for resources to have multiple types. When a resource is
       encountered with two or more types that have different python classes
       registered for them, a new python class is created. This new class
       subclasses all applicable registered classes.

       If you want to perform this classification manually (to, for example,
       instantiate the correct class for an arbitrary URI), you can do so by
       calling Resource.classify. You can also create a new instance of a
       Resource by calling .new on a subclass.
    """

    prefixes = {
        "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    }

    scalars = frozenset(("rdfs:label",))

    lang = "en"

    rdf_classes = frozenset()

    global_profile = Profile()

    def __init__(self, graph, subject):
        self.graph = graph
        if not isinstance(subject, NamedNode) and not isinstance(subject, BlankNode):
            subject = NamedNode(subject)
        self.subject = subject

    @classmethod
    def new(cls, graph, subject=None):
        """Add type information to the graph for a new instance of this Resource."""
        # for prefix, Prefix in cls.prefixes.iteritems():
        # graph.bind(prefix, Prefix)
        if subject is None:
            subject = BlankNode()
        if not isinstance(subject, NamedNode):
            subject = NamedNode(subject)
        for rdf_class in cls.rdf_classes:
            graph.add(Triple(subject, cls.resolve("rdf:type"), rdf_class))
        return cls(graph, subject)

    def erase(self):
        """Erase all triples for this resource from the graph."""
        self.graph.removeMatches(subject=self.subject)

    def is_a(self):
        """Test whether this resource's subject has all of its RDF classes applied."""
        for rdf_class in self.rdf_classes:
            if (self.subject, self.resolve("rdf:type"), rdf_class) not in self.graph:
                return False
        return True

    @classmethod
    def resolve(cls, key):
        """Resolve a name using the class prefixes, then the global profile.

        Raise ValueError if the profile returns None for an unknown term.
        Graph matching would otherwise treat None as a wildcard.
        """
        expanded = cls.prefixes.expand(key)
        if expanded is not None:
            return expanded
        resolved = cls.global_profile.resolve(key)
        if resolved is None:
            raise ValueError(f"Could not resolve {key!r}")
        return resolved

    def __eq__(self, other):
        if isinstance(other, Resource):
            return self.subject == other.subject
        elif isinstance(other, NamedNode) or isinstance(other, str):
            return str(self.subject) == str(other)
        return NotImplemented

    def __ne__(self, other):
        eq = self.__eq__(other)
        if eq is NotImplemented:
            return NotImplemented
        else:
            return not eq

    def __hash__(self):
        return hash(self.subject)

    def bare_literals(self, predicate):
        """Return the objects for a predicate that are simple literals.

        A simple literal has no language and the datatype xsd:string, which
        RDF 1.1 Concepts 3.3 gives every literal written without one.
        """
        return [
            obj
            for obj in self.graph.objects(self.subject, predicate)
            if isinstance(obj, Literal)
            and obj.language is None
            and obj.datatype == XSD_STRING
        ]

    def objects_by_lang(self, predicate, lang=None, direction=None):
        """Return objects matching the requested language and base direction.

        With no language specified, match any language tag. An empty string
        selects bare literals and ignores direction. Otherwise, direction
        can restrict the results to ``ltr`` or ``rtl``.
        """
        if lang == "":
            return self.bare_literals(predicate)
        if direction is not None:
            direction = direction.lower()
        return [
            obj
            for obj in self.graph.objects(self.subject, predicate)
            if hasattr(obj, "language")
            and (lang_match(lang, obj.language) if lang else obj.language is not None)
            and (direction is None or obj.direction == direction)
        ]

    def objects_by_datatype(self, predicate, datatype=None):
        """Return the literal objects for a predicate, selected by datatype.

        With a datatype, the literals that have it. With ``""``, the simple
        literals, as :meth:`bare_literals` returns them. With None, the
        literals whose datatype is outside the three implied datatypes
        ``xsd:string``, ``rdf:langString`` and ``rdf:dirLangString``.
        This also excludes an explicit ``"v"^^xsd:string``, which denotes
        the same term as ``"v"``.
        """
        if datatype:
            return [
                obj
                for obj in self.graph.objects(self.subject, predicate)
                if isinstance(obj, Literal) and obj.datatype == datatype
            ]
        elif datatype == "":
            return self.bare_literals(predicate)
        else:
            return [
                obj
                for obj in self.graph.objects(self.subject, predicate)
                if isinstance(obj, Literal) and obj.datatype not in IMPLIED_DATATYPES
            ]

    def objects_by_type(self, predicate, resource_class=None):
        """Return the objects of a predicate that classify as resource_class.

        Only IRIs and blank nodes are considered, and they are returned as
        they are in the graph, not as Resources. If resource_class is None,
        every IRI and blank node object is returned.
        """
        selected_objects = []
        for obj in self.graph.objects(self.subject, predicate):
            if isinstance(obj, BlankNode) or isinstance(obj, NamedNode):
                if resource_class is None or isinstance(
                    self.classify(self.graph, obj), resource_class
                ):
                    selected_objects.append(obj)
        return selected_objects

    def objects(self, predicate):
        """Return all objects of a predicate."""
        return list(self.graph.objects(self.subject, predicate))

    def object_of(self, predicate=None):
        """Yield the subjects that have this resource as an object of predicate.

        The subjects are classified as Resources. With no predicate, yield
        (subject, predicate) pairs for every triple whose object is this
        resource.
        """
        if predicate is None:
            if type(self.graph) is Graph:
                pairs = self.graph._subject_predicates(self.subject)
            else:
                # A custom graph may filter or reorder its matches.
                pairs = (
                    (t.subject, t.predicate)
                    for t in self.graph.match(None, None, self.subject)
                )
            for subject, prop in pairs:
                yield self.classify(self.graph, subject), prop
        else:
            predicate = self.resolve(predicate)
            for subject in self.graph.subjects(predicate, self.subject):
                yield self.classify(self.graph, subject)

    def __getitem__(self, key):
        """Fetch the objects of a predicate of this subject, dictionary-style.

        This is the primary mechanism for predicate access. You can either
        provide a predicate name, as a complete URL or prefixed name:

        resource['rdfs:label']
        resource['http://www.w3.org/2000/01/rdf-schema#label']

        Or a predicate name and a datatype or language:

        resource['rdfs:label', 'en']

        A scalar selects preferred-language literals first, then IRIs, blank
        nodes and triple terms together, then typed literals, then plain
        strings. Ties raise ValueError. A triple term is returned unchanged.

        Passing in a value of None will result in all values for the predicate
        in question being returned.
        """
        predicate, objects = self._objects_for_key(key)
        if predicate not in self.scalars or (isinstance(key, tuple) and key[1] is None):

            def getitem_iter_results():
                for obj in objects:
                    yield self.classify(self.graph, obj)

            return getitem_iter_results()
        else:
            return self.classify(self.graph, util.one_or_none(objects))

    def get_scalar(self, key):
        """Fetch like __getitem__, but treat the key as a scalar even if it isn't.

        Expect random exceptions if using this carelessly.
        """
        predicate, objects = self._objects_for_key(key)
        return self.classify(self.graph, util.one_or_none(objects))

    # Set item

    def __setitem__(self, key, value):
        """Set the objects of a predicate of this subject, dictionary-style.

        Return 'self', for easy chaining.

        A single Triple can replace a scalar value. Language and datatype
        filters require a matching literal.

        1) Setting a predicate without a filter replaces the set of all objects
           for that predicate. The exception is assigning a Literal object with
           a language to a scalar predicate. This will only replace objects that
           share its language, though any resources or datatyped literals will
           be removed.

        2) Setting a predicate with a filter will only replace objects that
           match the specified filter, including all resource references for
           language or datatype filters. The exception is scalars, where
           datatyped literals and objects will replace everything else, and
           language literals can co-exist but will replace all datatyped
           literals.

        3) Attempting to set a literal that doesn't make sense will raise a
           ValueError. For example, including an english or dateTime literal
           when setting a predicate's objects using a French language filter
           will result in a ValueError. Triple terms can only be assigned
           without a language, datatype or class filter.
        """
        predicate, lang, datatype, rdf_class = self._interpret_key(key)
        value = literalize(self.graph, value, lang, datatype)
        if not isinstance(key, tuple):
            # Implicit specification.
            objects = self._objects_for_implicit_set(predicate, value)
        else:
            # Explicit specification.
            objects = self._objects_for_explicit_set(
                predicate, value, lang, datatype, rdf_class
            )
        for obj in objects:
            self.graph.remove(Triple(self.subject, predicate, obj))
        if isinstance(value, frozenset):
            for obj in value:
                if isinstance(obj, Resource):
                    self.graph.add(Triple(self.subject, predicate, obj.subject))
                else:
                    self.graph.add(Triple(self.subject, predicate, obj))
        else:
            if isinstance(value, Resource):
                self.graph.add(Triple(self.subject, predicate, value.subject))
            else:
                self.graph.add(Triple(self.subject, predicate, value))

        return self

    # Delete item

    def __delitem__(self, key):
        """Delete the objects of a predicate of this subject, dictionary-style.

        del resource[key] will always remove the same things from the graph as
        resource[key] returns.
        """
        predicate, objects = self._objects_for_key(key)
        for obj in objects:
            self.graph.remove(Triple(self.subject, predicate, obj))

    # Membership test

    def __contains__(self, predicate):
        """Test whether a predicate or filtered predicate is present.

        Use the same logic as __getitem__.
        """
        predicate, objects = self._objects_for_key(predicate)
        if objects:
            return True
        return False

    def __iter__(self):
        yield from self.graph.predicate_objects(self.subject)

    @classmethod
    def in_graph(cls, graph):
        """Iterate through all instances of this Resource in the graph."""
        if not cls.rdf_classes:
            return set()
        predicate = cls.resolve("rdf:type")
        classes = iter(cls.rdf_classes)
        subjects = set(graph.subjects(predicate, next(classes)))
        for rdf_class in classes:
            if not subjects:
                break
            subjects.intersection_update(graph.subjects(predicate, rdf_class))
        return {cls(graph, subject) for subject in subjects}

    def __repr__(self):
        return "<%r: %s>" % (type(self), self.subject)

    def __str__(self):
        label = self["rdfs:label"]
        if label:
            return label.value
        else:
            return str(self.subject)

    @classmethod
    def classify(cls, graph, obj):
        """Classify an object into an appropriate registered class, or Resource.

        May create a new class if necessary that is a subclass of two or more
        registered Resource classes.
        """
        if obj is None:
            return None
        if isinstance(obj, (Literal, Triple)):
            return obj
        types = frozenset(graph.objects(obj, cls.resolve("rdf:type")))
        python_classes = tuple(
            cls._meta_resource._classes[t]
            for t in types
            if t in cls._meta_resource._classes
        )
        if len(python_classes) == 0:
            return Resource(graph, obj)
        elif len(python_classes) == 1:
            return python_classes[0](graph, obj)
        else:
            if types not in cls._meta_resource._classes:
                the_class = cls._meta_resource.__new__(
                    cls._meta_resource,
                    "".join(python_class.__name__ for python_class in python_classes),
                    python_classes,
                    {"_autocreate": True},
                )
                cls._meta_resource._classes[types] = the_class
                the_class.rdf_classes = frozenset(types)
            return cls._meta_resource._classes[types](graph, obj)

    def _interpret_key(self, key):
        """Split a key into a predicate and an optional language or datatype."""
        lang = None
        datatype = None
        rdf_class = None
        if isinstance(key, tuple) and len(key) >= 2:
            if key[1] is None:
                pass  # All values are already None, do nothing.
            elif isinstance(key[1], MetaResource):
                rdf_class = key[1]
            elif is_language(key[1]):
                lang = key[1]
            else:
                datatype = self._interpret_datatype(key[1])
            predicate = self.resolve(key[0])
        else:
            predicate = self.resolve(key)
        if not isinstance(key, tuple) and predicate in self.scalars:
            lang = self.lang
        return predicate, lang, datatype, rdf_class

    def _interpret_datatype(self, datatype):
        """Treat an xsd:string datatype as a plain literal."""
        if datatype == "":
            return ""
        elif datatype == "http://www.w3.org/2001/XMLSchema#string":
            return ""
        else:
            return datatype

    def _scalar_objects(self, predicate, lang):
        """Select the first nonempty fallback group in one pass.

        Keep all ties so scalar reads can reject ambiguity and deletion
        can remove every value in the selected group.
        """
        preferred, resources, typed, plain = [], [], [], []
        for obj in self.graph.objects(self.subject, predicate):
            if isinstance(obj, Literal):
                if obj.language is not None:
                    if lang_match(lang, obj.language):
                        preferred.append(obj)
                elif obj.datatype == XSD_STRING:
                    plain.append(obj)
                else:
                    typed.append(obj)
            elif isinstance(obj, (NamedNode, BlankNode, Triple)):
                resources.append(obj)
        return preferred or resources or typed or plain

    def _objects_for_key(self, key):
        """Find the objects a key selects for dictionary-style access.

        This serves __getitem__, __delitem__, __contains__, and pretty much
        everything but __setitem__.
        """
        predicate, lang, datatype, rdf_class = self._interpret_key(key)
        if lang is None and datatype is None and rdf_class is None:
            objects = self.objects(predicate)
        elif lang and not isinstance(key, tuple) and predicate in self.scalars:
            objects = self._scalar_objects(predicate, lang)
        elif lang:
            objects = self.objects_by_lang(predicate, lang)
            if predicate not in self.scalars:
                objects += self.objects_by_type(predicate)
        elif datatype:
            objects = self.objects_by_datatype(predicate, datatype)
            if predicate not in self.scalars:
                objects += self.objects_by_type(predicate)
        elif rdf_class:
            objects = self.objects_by_type(predicate, rdf_class)
        elif lang == "" or datatype == "":
            objects = self.bare_literals(predicate)
        else:
            raise KeyError("Invalid key: " + repr(key))
        return predicate, objects

    def _scalar_references(self, predicate):
        """Collect the nonliteral values replaced by a scalar language assignment."""
        return [
            obj
            for obj in self.graph.objects(self.subject, predicate)
            if isinstance(obj, (NamedNode, BlankNode, Triple))
        ]

    def _objects_for_implicit_set(self, predicate, value):
        """Find the objects to remove for a set with implicit type information.

        These are the objects that a dictionary-style set removes from the graph.
        """
        if (
            isinstance(value, frozenset)
            or (isinstance(value, tuple) and not isinstance(value, (Literal, Triple)))
        ) and predicate in self.scalars:
            raise ValueError("Cannot store sequences in scalars")
        elif (
            predicate in self.scalars and isinstance(value, Literal) and value.language
        ):
            return (
                self.objects_by_lang(predicate, value.language)
                + self.objects_by_datatype(predicate)
                + self._scalar_references(predicate)
                + self.bare_literals(predicate)
            )
        else:
            return self.objects(predicate)

    def _objects_for_explicit_set(self, predicate, value, lang, datatype, rdf_class):
        """Find the objects to remove for a set with explicit type information.

        These are the objects that a dictionary-style set removes from the graph.
        """
        if not check_objects(self.graph, value, lang, datatype, rdf_class):
            raise ValueError("Improper value provided.")
        if lang and predicate in self.scalars:
            return (
                self.objects_by_lang(predicate, lang)
                + self.objects_by_datatype(predicate)
                + self._scalar_references(predicate)
            )
        elif lang and predicate not in self.scalars:
            return self.objects_by_lang(predicate, lang) + self.objects_by_type(
                predicate
            )
        elif predicate in self.scalars:
            return self.objects(predicate)
        elif datatype:
            return self.objects_by_datatype(predicate, datatype) + self.objects_by_type(
                predicate
            )
        elif rdf_class:
            return self.objects_by_type(predicate, rdf_class)

    def copy(self, target_subject):
        """Copy all triples with this resource as subject to target_subject.

        Return the target subject, classified.
        """
        if not isinstance(target_subject, NamedNode) and not isinstance(
            target_subject, BlankNode
        ):
            target_subject = NamedNode(target_subject)
        # Collected first: changing the graph ends an open match.
        pairs = list(self.graph.predicate_objects(self.subject))
        self.graph.addAll((target_subject, p, o) for p, o in pairs)
        return self.classify(self.graph, target_subject)

    def as_(self, target_class):
        return target_class(self.graph, self.subject)


class List(Resource):
    """Convenience class for dealing with RDF lists.

    Requires considerable use of ``as_``, due to the utter lack of type
    information on said lists.
    """

    scalars = frozenset(("rdf:first", "rdf:rest"))

    def __iter__(self):
        """Iterate over the list's items rather than its predicates and objects."""
        current = self
        while current.subject != self.resolve("rdf:nil"):
            yield current["rdf:first"]
            current = current["rdf:rest"]
            if current.subject != self.resolve("rdf:nil"):
                current = current.as_(type(self))

    @classmethod
    def is_list(cls, node, graph):
        """Determine if a given node is plausibly the subject of a list element."""
        return next(graph.objects(node, cls.resolve("rdf:rest")), None) is not None


def literalize(graph, value, lang, datatype):
    """Convert a value or a sequence of values to Literals or Resources."""
    if (
        isinstance(value, set)
        or isinstance(value, frozenset)
        or isinstance(value, list)
        or (isinstance(value, tuple) and not isinstance(value, (Literal, Triple)))
    ):
        return frozenset(objectify_value(graph, v, lang, datatype) for v in value)
    else:
        return objectify_value(graph, value, lang, datatype)


def objectify_value(graph, value, lang=None, datatype=None):
    """Convert a single value into a Literal, a Resource or a triple term."""
    if isinstance(value, BlankNode) or isinstance(value, NamedNode):
        return Resource.classify(graph, value)
    elif isinstance(value, (Literal, Triple, Resource)):
        return value
    elif isinstance(value, str):
        return Literal(value, language=lang, datatype=datatype)
    else:
        return Literal(value)


def check_objects(graph, value, lang, datatype, rdf_class):
    """Check that value, or each item in it, fits the explicit access key."""
    if isinstance(value, Triple):
        return False
    if isinstance(value, frozenset) or (
        isinstance(value, tuple) and not isinstance(value, Literal)
    ):
        for v in value:
            if (
                (
                    lang
                    and (not hasattr(v, "language") or not lang_match(v.language, lang))
                )
                or (datatype and getattr(v, "datatype", None) != datatype)
                or (rdf_class and not isinstance(v, rdf_class))
            ):
                return False
        return True
    else:
        return (
            (lang and lang_match(value.language, lang))
            or (datatype and value.datatype == datatype)
            or (rdf_class and isinstance(value, rdf_class))
        )
