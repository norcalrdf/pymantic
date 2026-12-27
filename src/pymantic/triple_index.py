"""A set of triples of integer term ids, indexed as adjacency rows.

Each triple is one packed int key in a dict, which gives membership and
insertion order, plus one value in each of three orderings (SPO, POS and
OSP). An ordering is a dict from a first-column id to a row: the sorted
packed ``second << 32 | third`` values of the triples with that first id. A
pattern with its first position bound is one dict lookup, and with its
second bound too a bisect within the row.

The index is built to add almost no objects for the cyclic garbage collector
to walk. A row is a tuple, and CPython's collector untracks a tuple holding
only ints, so an ordering costs the collector one dict however many rows it
holds. Adding a value rebuilds the tuple, which costs its length, so a row
longer than `LIST_DEGREE` (rdf:type in POS, say) is a list instead and takes
inserts in place; only those few rows are tracked.

Adds go to a pending list of packed keys, moved into the orderings by the
next query that needs them. A small pending list is inserted value by value,
except that a list row taking many of its values is rebuilt with one sort.
A larger one (a bulk load, or a big batch) is folded: sorted per ordering
and grouped by first id, so each row it touches is rebuilt once.

Ids must be in ``range(2**32)``. ``None`` is a wildcard in `match`.
"""

from bisect import bisect_left, insort

__all__ = ["FOLD_DIVISOR", "FOLD_MIN", "LIST_DEGREE", "TripleIndex"]

# A row holding more than LIST_DEGREE values is a list rather than a tuple.
LIST_DEGREE = 256

# Pending adds are folded, rather than inserted one by one, when there are
# more than FOLD_MIN of them and more than 1/FOLD_DIVISOR of the index.
FOLD_MIN = 1024
FOLD_DIVISOR = 32

# A merge that inserts more than this many values into one list row
# rebuilds the row with one sort instead. Inserting a value moves half the
# row, and the sort costs about as much as 100 such moves on CPython 3.14
# and 200 on PyPy 3.12, whatever the row's length.
_REBUILD_MIN = 128

# remove_many filters a row in one pass when it removes more than this many
# of its values; fewer are deleted one by one with bisect.
_FILTER_MIN = 32

_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF
_STEP32 = 1 << 32

_SPO, _POS, _OSP = 0, 1, 2

_RANGE = "TripleIndex ids must be in range(2**32)"
_CHANGED = "TripleIndex changed during iteration"
_DETACHED = "TripleIndex has been detached"
_DISAGREE = "TripleIndex orderings disagree with its keys"


def _changed(index):
    """Return the error for a generator whose index changed under it."""
    return RuntimeError(_DETACHED if index._detached else _CHANGED)


def _in_range(s, p, o):
    """Return whether s, p and o are all in range(2**32).

    An id out of range packs to some other triple's key, so check before
    using a packed key.
    """
    return 0 <= s <= _MASK32 and 0 <= p <= _MASK32 and 0 <= o <= _MASK32


def _check_range(s, p, o):
    """Raise OverflowError unless s, p and o are all in range(2**32)."""
    if not _in_range(s, p, o):
        raise OverflowError(_RANGE)


def _rotated(keys):
    """Yield the packed SPO keys as packed keys of each ordering.

    POS and OSP keys are the SPO key rotated by one and two places.
    """
    yield keys
    yield [(k & _MASK64) << 32 | k >> 64 for k in keys]
    yield [(k & _MASK32) << 64 | k >> 32 for k in keys]


def _row(values):
    """Return a row for a fresh sorted list of values."""
    return tuple(values) if len(values) <= LIST_DEGREE else values


def _insert(rows, a, v, crowded):
    """Insert value `v` into the row of `a`.

    If that row is a list, add `v` to the values `crowded` holds for it, for
    `_insert_crowded`.
    """
    row = rows.get(a)
    if row is None:
        rows[a] = (v,)
    elif type(row) is tuple:
        i = bisect_left(row, v)
        if len(row) < LIST_DEGREE:
            rows[a] = row[:i] + (v,) + row[i:]
        else:
            row = list(row)
            row.insert(i, v)
            rows[a] = row
    else:
        values = crowded.get(a)
        if values is None:
            crowded[a] = [v]
        else:
            values.append(v)


def _insert_crowded(rows, crowded):
    """Insert the values `crowded` holds for each list row.

    Insert them one by one if there are few, otherwise by sorting them into a
    new row, so a big batch into one long row is not quadratic.
    """
    for a, values in crowded.items():
        row = rows[a]
        if len(values) <= _REBUILD_MIN:
            for v in values:
                insort(row, v)
        else:
            # Two sorted runs, once the values are sorted, which list.sort
            # merges in linear time.
            values.sort()
            values += row
            values.sort()
            rows[a] = values


def _delete(rows, a, v):
    """Delete value `v` from the row of `a`, dropping the row if empty."""
    row = rows.get(a)
    # The keys dict says the value is present, so a miss here means the
    # orderings and the keys disagree.
    if row is None:
        raise RuntimeError(_DISAGREE)
    i = bisect_left(row, v)
    if i == len(row) or row[i] != v:
        raise RuntimeError(_DISAGREE)
    if len(row) == 1:
        del rows[a]
    elif type(row) is tuple:
        rows[a] = row[:i] + row[i + 1 :]
    else:
        del row[i]


def _merge_sorted(rows, packed):
    """Merge sorted packed keys of one ordering into its rows."""
    i = 0
    n = len(packed)
    while i < n:
        a = packed[i] >> 64
        j = bisect_left(packed, (a + 1) << 64, i)
        old = rows.get(a)
        if j == i + 1 and old is None:
            rows[a] = (packed[i] & _MASK64,)
        else:
            values = [k & _MASK64 for k in packed[i:j]]
            if old is not None:
                # Two sorted runs, which list.sort merges in linear time.
                values += old
                values.sort()
            rows[a] = _row(values)
        i = j


def _remove_values(rows, a, gone):
    """Remove the set of values `gone` from the row of `a`."""
    if len(gone) <= _FILTER_MIN:
        for v in gone:
            _delete(rows, a, v)
        return
    row = rows.get(a)
    if row is None:
        raise RuntimeError(_DISAGREE)
    kept = [v for v in row if v not in gone]
    if len(kept) != len(row) - len(gone):
        raise RuntimeError(_DISAGREE)
    if kept:
        rows[a] = _row(kept)
    else:
        del rows[a]


class ChangeCounter:
    """Hold a version that several indexes move together.

    Each moves it before each change it makes, as it moves its own, so a
    reader of all of them checks one value.
    """

    __slots__ = ("version",)

    def __init__(self):
        self.version = 0


class TripleIndex:
    """Triples of int ids with SPO, POS and OSP adjacency rows.

    `changes`, if given, is a `ChangeCounter` the index moves before every
    change, along with its own version: a dataset gives every one of its
    graphs' indexes the same one.
    """

    __slots__ = (
        "_keys",
        "_orders",
        "_pending",
        "_version",
        "_changes",
        "_store",
        "_detached",
        "folds",
    )

    def __init__(self, changes=None, *, store=None):
        # Packed key ``s << 64 | p << 32 | o`` to None, in insertion order.
        self._keys = {}
        # SPO, POS and OSP, each a dict from first-column id to its row.
        self._orders = ({}, {}, {})
        # Packed keys of adds not yet in the orderings, in add order.
        self._pending = []
        # Bumped on every change, before the change is made: a reader
        # checks it after fetching each value, so a value fetched while a
        # row is being changed in place is never yielded.
        self._version = 0
        self._changes = changes
        self._store = store
        self._detached = False
        # How many times pending adds were folded into the orderings.
        self.folds = 0

    def __len__(self):
        if self._detached:
            raise RuntimeError(_DETACHED)
        return len(self._keys)

    def __contains__(self, spo):
        if self._detached:
            raise RuntimeError(_DETACHED)
        s, p, o = spo
        return _in_range(s, p, o) and (s << 64 | p << 32 | o) in self._keys

    def __iter__(self):
        if self._detached:
            raise RuntimeError(_DETACHED)
        return self._walk_keys()

    @property
    def version(self):
        """A value that changes before every change to the index."""
        return self._version

    @property
    def read_version(self):
        """Capture a guard at read startup, before yielding any results.

        A reader opened before freeze still needs to detect an intervening
        mutation. Only new readers of a frozen store can skip the checks.
        """
        if self._store is not None and self._store.frozen:
            return None
        return self._version

    def check(self, version):
        """Raise the RuntimeError the index's readers raise if it has changed.

        This is for a reader that does more work between fetching a triple
        and yielding it. The index has changed if its version is no longer
        `version`.
        """
        if self._version != version:
            raise _changed(self)

    def add(self, s, p, o):
        """Add a triple; return False if it was already present."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        # An id out of range would pack into some other triple's key, so
        # check before the key is used to look anything up.
        if not (0 <= s <= _MASK32 and 0 <= p <= _MASK32 and 0 <= o <= _MASK32):
            raise OverflowError(_RANGE)
        key = s << 64 | p << 32 | o
        keys = self._keys
        if key in keys:
            return False
        self._version += 1
        changes = self._changes
        if changes is not None:
            changes.version += 1
        self._pending.append(key)
        keys[key] = None
        return True

    def remove(self, s, p, o):
        """Remove a triple; raise KeyError if it is absent."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        _check_range(s, p, o)
        key = s << 64 | p << 32 | o
        if key not in self._keys:
            raise KeyError((s, p, o))
        self._version += 1
        changes = self._changes
        if changes is not None:
            changes.version += 1
        # Merge first so the triple is in the orderings, not pending.
        if self._pending:
            self._merge()
        del self._keys[key]
        spo, pos, osp = self._orders
        _delete(spo, s, p << 32 | o)
        _delete(pos, p, o << 32 | s)
        _delete(osp, o, s << 32 | p)

    def remove_many(self, spos):
        """Remove several triples, rebuilding each row they touch once.

        Raises KeyError, changing nothing, if any triple is absent.
        """
        if self._detached:
            raise RuntimeError(_DETACHED)
        keys = self._keys
        doomed = {}
        for s, p, o in spos:
            _check_range(s, p, o)
            key = s << 64 | p << 32 | o
            if key not in keys:
                raise KeyError((s, p, o))
            doomed[key] = None
        if not doomed:
            return
        self._version += 1
        changes = self._changes
        if changes is not None:
            changes.version += 1
        if self._pending:
            self._merge()
        for key in doomed:
            del keys[key]
        for rows, packed in zip(self._orders, _rotated(list(doomed))):
            gone = {}
            for k in packed:
                a = k >> 64
                values = gone.get(a)
                if values is None:
                    gone[a] = values = set()
                values.add(k & _MASK64)
            for a, values in gone.items():
                _remove_values(rows, a, values)

    def match(self, s, p, o):
        """Yield the (s, p, o) triples matching a pattern; None is a wildcard.

        Fully bound and fully unbound patterns use the keys; unbound yields
        in insertion order. The others read the row of the ordering whose
        first column is bound, in (second, third) id order.
        """
        if self._detached:
            raise RuntimeError(_DETACHED)
        if s is not None:
            if p is not None:
                if o is not None:
                    return self._lookup(s, p, o)
                return self._scan(_SPO, s, p)
            if o is not None:
                return self._scan(_OSP, o, s)
            return self._scan(_SPO, s, None)
        if p is not None:
            return self._scan(_POS, p, o)
        if o is not None:
            return self._scan(_OSP, o, None)
        return self._walk_keys()

    def subjects(self):
        """Yield each distinct subject id in id order."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        return self._distinct(_SPO)

    def predicates(self):
        """Yield each distinct predicate id in id order."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        return self._distinct(_POS)

    def objects(self):
        """Yield each distinct object id in id order."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        return self._distinct(_OSP)

    def object_counts(self):
        """Return a dict from each object id to its number of triples.

        The counts are the lengths of the OSP rows, read without visiting the
        triples.
        """
        if self._detached:
            raise RuntimeError(_DETACHED)
        if self._pending:
            self._merge()
        return {o: len(row) for o, row in self._orders[_OSP].items()}

    def ids(self):
        """Return the set of every id in any position."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        if self._pending:
            self._merge()
        spo, pos, osp = self._orders
        found = set(spo)
        found.update(pos)
        found.update(osp)
        return found

    def detach(self):
        """Free the index; every later call, and every live generator, raises."""
        if self._detached:
            return
        self._detached = True
        self._version += 1
        changes = self._changes
        if changes is not None:
            changes.version += 1
        self._keys = {}
        self._orders = ({}, {}, {})
        self._pending = []

    def flush(self):
        """Finish pending row updates before the owner allows unlocked reads."""
        if self._pending:
            self._merge()

    def _merge(self):
        """Move the pending adds into the orderings."""
        # A merge inserts into list rows in place but needs no version bump
        # of its own: a row reader merges before it starts, so every add a
        # later merge inserts was made after the reader started, and each
        # add bumped the version before the merge could touch a row.
        pending = self._pending
        self._pending = []
        if len(pending) > max(FOLD_MIN, len(self._keys) // FOLD_DIVISOR):
            for rows, packed in zip(self._orders, _rotated(pending)):
                packed.sort()
                _merge_sorted(rows, packed)
            self.folds += 1
            return
        spo, pos, osp = self._orders
        crowded = ({}, {}, {})
        spo_crowded, pos_crowded, osp_crowded = crowded
        for k in pending:
            s = k >> 64
            o = k & _MASK32
            _insert(spo, s, k & _MASK64, spo_crowded)
            _insert(pos, (k >> 32) & _MASK32, o << 32 | s, pos_crowded)
            _insert(osp, o, k >> 32, osp_crowded)
        for rows, values in zip(self._orders, crowded):
            if values:
                _insert_crowded(rows, values)

    # Every read does its work on the index (merging pending adds, finding
    # the row) when it is called, not on its generator's first next(), so a
    # caller that holds a lock around the call covers everything that
    # changes the index. A generator walks a live list row or the live keys
    # dict without a lock, so it checks the version after fetching each
    # value and before yielding it, and once more when the walk ends:
    # every change bumps the version before it touches a row, so a value
    # fetched mid-change, or a walk cut short by a row shrinking under it,
    # is caught. The check after the walk also catches a change made after
    # the last result, as dict iteration does.

    def _lookup(self, s, p, o):
        found = _in_range(s, p, o) and (s << 64 | p << 32 | o) in self._keys
        return self._one((s, p, o) if found else None, self.read_version)

    def _one(self, spo, version):
        if spo is not None:
            if version is not None and self._version != version:
                raise _changed(self)
            yield spo
        if version is not None and self._version != version:
            raise _changed(self)

    def _walk_keys(self):
        return self._keys_from(self.read_version)

    def triples(self, terms, triple_type):
        """Decode keys directly into term triples in insertion order."""
        if self._detached:
            raise RuntimeError(_DETACHED)
        return self._keys_from(self.read_version, terms, triple_type)

    def _keys_from(self, version, terms=None, triple_type=None):
        new = tuple.__new__
        try:
            for key in self._keys:
                if version is not None and self._version != version:
                    raise _changed(self)
                if terms is None:
                    yield (key >> 64, (key >> 32) & _MASK32, key & _MASK32)
                else:
                    # Avoid a second generator and an id tuple per result.
                    yield new(
                        triple_type,
                        (
                            terms[key >> 64],
                            terms[(key >> 32) & _MASK32],
                            terms[key & _MASK32],
                        ),
                    )
        except RuntimeError:
            # The dict's own "changed size during iteration", when another
            # thread changes it between checks: every change bumps the
            # version first, so report it as the index's change.
            if version is not None and self._version != version:
                raise _changed(self) from None
            raise
        if version is not None and self._version != version:
            raise _changed(self)

    def _scan(self, order, a, b):
        """Return the triples in the row of `a` in `order` matching `b`.

        Those are the ones whose second column is `b`, or all of them if `b`
        is None.
        """
        if self._pending:
            self._merge()
        row = self._orders[order].get(a, ())
        if b is not None and row:
            lo = b << 32
            row = row[bisect_left(row, lo) : bisect_left(row, lo + _STEP32)]
        return self._row_triples(order, a, row, self.read_version)

    def _row_triples(self, order, a, row, version):
        if order == _SPO:
            for v in row:
                if version is not None and self._version != version:
                    raise _changed(self)
                yield (a, v >> 32, v & _MASK32)
        elif order == _POS:
            for v in row:
                if version is not None and self._version != version:
                    raise _changed(self)
                yield (v & _MASK32, a, v >> 32)
        else:
            for v in row:
                if version is not None and self._version != version:
                    raise _changed(self)
                yield (v >> 32, v & _MASK32, a)
        if version is not None and self._version != version:
            raise _changed(self)

    def _distinct(self, order):
        if self._pending:
            self._merge()
        ids = sorted(self._orders[order])
        version = self.read_version
        return iter(ids) if version is None else self._ids_from(ids, version)

    def _ids_from(self, ids, version):
        for a in ids:
            if self._version != version:
                raise _changed(self)
            yield a
        if self._version != version:
            raise _changed(self)
