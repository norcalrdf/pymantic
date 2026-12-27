"""Read schema.org SHACL shapes, FHIR R5 observations and OWL classes.

These examples assume the structure of the sample documents. Each class
declares its RDF types locally so importing this module leaves the application's
class registry alone.
"""

from collections import defaultdict
from itertools import combinations

from pymantic.primitives import NamedNode, Prefix
from pymantic.rdf import List, Resource

__all__ = ["Coding", "NodeShape", "Observation", "OwlClass"]

SH = Prefix("http://www.w3.org/ns/shacl#")
FHIR = Prefix("http://hl7.org/fhir/")
OWL = Prefix("http://www.w3.org/2002/07/owl#")


class PropertyShape(Resource):
    prefixes = {"sh": SH}
    scalars = ("sh:path", "sh:or")

    def alternatives(self):
        """Read the node constraints in RDF list order."""
        head = self["sh:or"]
        if head is None:
            return ()
        return tuple(
            node.subject
            for option in head.as_(List)
            for node in option.as_(PropertyShape)["sh:node"]
        )


class NodeShape(Resource):
    """Read property paths and alternatives in a schema.org SHACL shape."""

    rdf_classes = frozenset({SH("NodeShape")})
    prefixes = PropertyShape.prefixes

    def properties(self):
        """Yield each property path and its alternative node shapes."""
        for value in self["sh:property"]:
            prop = value.as_(PropertyShape)
            yield prop["sh:path"].subject, prop.alternatives()


class FhirElement(Resource):
    prefixes = {"f": FHIR}
    scalars = ("f:v", "f:status", "f:code", "f:coding")

    def primitive(self, key):
        """Unwrap the value of a FHIR primitive element, if present."""
        element = self[key]
        if element is not None:
            literal = element.as_(FhirElement)["f:v"]
            if literal is not None:
                return literal.value
        return ""


class Coding(FhirElement):
    """Find codes from different systems that share a FHIR coding list."""

    scalars = ("f:system",)

    def _lists(self):
        # A coding may be in the middle of a list or in a shared tail.
        # Follow every predecessor, keeping each cell only once.
        pending = list(self.object_of("rdf:first"))
        seen = set()
        while pending:
            cell = pending.pop()
            if cell.subject in seen:
                continue
            seen.add(cell.subject)
            for owner in cell.object_of(FHIR("coding")):
                yield owner.subject, cell.subject
            pending.extend(cell.object_of("rdf:rest"))

    @classmethod
    def pairs_in_dataset(cls, dataset):
        """Yield graph name, concept, and two (system, code) pairs.

        Each distinct cross-system pair occurs once per coding list.
        Co-occurrence alone does not imply equivalent meanings.
        """
        for graph in dataset.graphs:
            groups = defaultdict(set)
            for subject in graph.subjects(predicate=FHIR("system")):
                coding = cls(graph, subject)
                lists = list(coding._lists())
                if not lists:
                    continue
                system = coding.primitive("f:system")
                code = coding.primitive("f:code")
                if system and code:
                    for key in lists:
                        groups[key].add((system, code))
            for (owner, _), codes in groups.items():
                for left, right in combinations(sorted(codes), 2):
                    if left[0] != right[0]:
                        yield graph.uri, owner, left, right


class Observation(FhirElement):
    """Read the status and coding values of a FHIR R5 observation."""

    rdf_classes = frozenset({FHIR("Observation")})

    @classmethod
    def in_dataset(cls, dataset):
        """Yield observations per graph, including the default graph.

        Store each document in its own graph. Two documents may use the
        same observation IRI. Check observation.graph.uri for its source.
        """
        for graph in dataset.graphs:
            yield from cls.in_graph(graph)

    @property
    def status(self):
        return self.primitive("f:status")

    def codes(self):
        """Follow the observation's CodeableConcept to its ordered codings."""
        concept = self["f:code"]
        if concept is None:
            return ()
        head = concept.as_(FhirElement)["f:coding"]
        if head is None:
            return ()
        return tuple(c.as_(FhirElement).primitive("f:code") for c in head.as_(List))


class OwlClass(Resource):
    """Read labels and direct named parents in an OWL ontology."""

    rdf_classes = frozenset({OWL("Class")})
    prefixes = {"owl": OWL}

    def labels(self):
        """Read all labels, including those outside the preferred language."""
        return tuple(sorted(label.value for label in self["rdfs:label", None]))

    def parents(self):
        """Return named superclasses, skipping anonymous restrictions."""
        return tuple(
            sorted(
                parent.subject
                for parent in self["rdfs:subClassOf"]
                if isinstance(parent.subject, NamedNode)
            )
        )
