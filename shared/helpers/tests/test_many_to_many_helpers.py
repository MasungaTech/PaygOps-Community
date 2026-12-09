from shared.helpers.many_to_many_helpers import edit_many_to_many
from shared.logger.loggers import Error
import pytest


class _FakeQuery:
    def __init__(self, objects):
        self._objects = list(objects)

    def filter(self, predicate):
        return [obj for obj in self._objects if predicate(obj)]


class _FakeRelated:
    def __init__(self, items=None):
        self._items = list(items or [])

    def __iter__(self):
        return iter(self._items)

    def add(self, objects):
        for obj in objects:
            if obj not in self._items:
                self._items.append(obj)

    def remove(self, objects):
        for obj in objects:
            if obj in self._items:
                self._items.remove(obj)


class _Obj:
    def __init__(self, id):
        self.id = id


def test_edit_many_to_many_skips_when_columns_omitted():
    current = _Obj(1)
    other = _Obj(2)
    target = type('Target', (), {'tags': _FakeRelated([current])})()

    edit_many_to_many(target, 'tags', {'notes': 'only notes'}, _FakeQuery([current, other]))

    assert [o.id for o in target.tags] == [1]


def test_edit_many_to_many_clears_when_legacy_empty_list_provided():
    current = _Obj(1)
    other = _Obj(2)
    target = type('Target', (), {'tags': _FakeRelated([current])})()

    edit_many_to_many(target, 'tags', {'tags_ids': []}, _FakeQuery([current, other]))

    assert [o.id for o in target.tags] == []


def test_edit_many_to_many_adds_and_removes_with_explicit_keys():
    current = _Obj(1)
    other = _Obj(2)
    target = type('Target', (), {'tags': _FakeRelated([current])})()

    edit_many_to_many(
        target,
        'tags',
        {'add_tags_ids': [2], 'remove_tags_ids': [1]},
        _FakeQuery([current, other]),
    )

    assert [o.id for o in target.tags] == [2]


def test_edit_many_to_many_rejects_same_id_add_and_remove():
    current = _Obj(1)
    target = type('Target', (), {'tags': _FakeRelated([current])})()

    with pytest.raises(Error):
        edit_many_to_many(
            target,
            'tags',
            {'add_tags_ids': [1], 'remove_tags_ids': [1]},
            _FakeQuery([current]),
        )
