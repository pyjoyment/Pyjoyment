import Pyjo.Cache

from Pyjo.Test import *


with subtest('Basics'):
    cache = Pyjo.Cache.new(max_keys=2)
    is_ok(cache.get('foo'), None, 'no result')
    cache.set('foo', 'bar')
    is_ok(cache.get('foo'), 'bar', 'right result')
    cache.set('bar', 'baz')
    is_ok(cache.get('foo'), 'bar', 'right result')
    is_ok(cache.get('bar'), 'baz', 'right result')
    cache.set('baz', 'yada')
    is_ok(cache.get('foo'), None, 'no result')
    is_ok(cache.get('bar'), 'baz', 'right result')
    is_ok(cache.get('baz'), 'yada', 'right result')
    cache.set('yada', 23)
    is_ok(cache.get('foo'), None, 'no result')
    is_ok(cache.get('bar'), None, 'no result')
    is_ok(cache.get('baz'), 'yada', 'right result')
    is_ok(cache.get('yada'), 23, 'right result')
    cache.max_keys = 1
    cache.set('one', 1).set('two', 2)
    is_ok(cache.get('one'), None, 'no result')
    is_ok(cache.get('two'), 2, 'right result')

with subtest('Bigger cache'):
    cache = Pyjo.Cache.new(max_keys=3)
    is_ok(cache.get('foo'), None, 'no result')
    is_ok(cache.set('foo', 'bar').get('foo'), 'bar', 'right result')
    cache.set('bar', 'baz')
    is_ok(cache.get('foo'), 'bar', 'right result')
    is_ok(cache.get('bar'), 'baz', 'right result')
    cache.set('baz', 'yada')
    is_ok(cache.get('foo'), 'bar', 'right result')
    is_ok(cache.get('bar'), 'baz', 'right result')
    is_ok(cache.get('baz'), 'yada', 'right result')
    cache.set('yada', 23)
    is_ok(cache.get('foo'), None, 'no result')
    is_ok(cache.get('bar'), 'baz', 'right result')
    is_ok(cache.get('baz'), 'yada', 'right result')
    is_ok(cache.get('yada'), 23, 'right result')

with subtest('Replacing a value in a full cache keeps the other entries'):
    cache = Pyjo.Cache.new(max_keys=3)
    cache.set('a', 1).set('b', 2).set('c', 3)
    # The cache is full; replacing a key that is not the oldest must not evict the oldest one
    cache.set('c', 30)
    is_ok(cache.get('a'), 1, 'the oldest entry is kept')
    is_ok(cache.get('b'), 2, 'other entry kept')
    is_ok(cache.get('c'), 30, 'replaced value')
    # The replaced key keeps its place in the queue, so a new key still evicts the oldest
    cache.set('d', 4)
    is_ok(cache.get('a'), None, 'the oldest entry is evicted')
    is_ok(cache.get('c'), 30, 'the replaced entry is kept')
    is_ok(cache.get('d'), 4, 'the new entry')

with subtest('Cache disabled'):
    cache = Pyjo.Cache.new(max_keys=0)
    is_ok(cache.get('foo'), None, 'no result')
    is_ok(cache.set('foo', 'bar').get('foo'), None, 'no result')

    cache = Pyjo.Cache.new(max_keys=-1)
    is_ok(cache.get('foo'), None, 'no result')
    cache.set('foo', 'bar')
    is_ok(cache.get('foo'), None, 'no result')

done_testing()
