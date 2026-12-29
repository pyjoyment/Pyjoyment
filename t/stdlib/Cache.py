import Pyjo.Cache

from Pyjo.Test import *

import copy
import os
import pickle
import signal
import threading
import warnings


with subtest('A container'):
    cache = Pyjo.Cache.new(max_keys=2)
    is_ok(len(cache), 0, 'empty')
    ok(not cache, 'false when empty, as a container')
    cache.set('foo', 'bar').set('bar', 'baz').set('baz', 'yada')
    is_ok(len(cache), 2, 'limited by max_keys')
    ok(cache, 'true with values')
    ok('foo' not in cache, 'oldest key evicted')
    ok('bar' in cache, 'key kept')
    ok('baz' in cache, 'newest key')
    throws_ok(lambda: [] in cache, TypeError, 'unhashable key raises TypeError, as in a dict')

with subtest('Cached None'):
    cache = Pyjo.Cache.new()
    cache.set('foo', None)
    is_ok(cache.get('foo'), None, 'value is None')
    ok('foo' in cache, 'but the key is cached')

with subtest('Keys of Python types'):
    cache = Pyjo.Cache.new()
    cache.set(('GET', '/'), 'index').set(23, 'number').set(frozenset({'a'}), 'set')
    is_ok(cache.get(('GET', '/')), 'index', 'tuple key')
    is_ok(cache.get(23), 'number', 'int key')
    is_ok(cache.get(frozenset({'a'})), 'set', 'frozenset key')
    is_ok(len(cache), 3, 'three values')

with subtest('Updated value keeps its place'):
    cache = Pyjo.Cache.new(max_keys=3)
    cache.set('a', 1).set('b', 2).set('c', 3).set('b', 4)
    # The value is not read before the eviction, as an entry that has been used is kept
    cache.max_keys = 2
    cache.set('d', 5)
    ok('a' not in cache, 'first evicted')
    ok('b' not in cache, 'second evicted')
    is_ok(cache.get('c'), 3, 'third kept')
    is_ok(cache.get('d'), 5, 'new value')


# The hash of the oldest key is read when it is evicted, in the middle of the eviction
class Key:
    evicted = None

    def __hash__(self):
        if (evicted := self.evicted) is not None:
            self.evicted = None
            evicted()
        return 23


with subtest('Evictions in two threads at the same time'):

    def evicted():
        thread.start()

        # The other thread waits for the end of this eviction, so it does not end here
        thread.join(0.2)

    key = Key()
    cache = Pyjo.Cache.new(max_keys=2)
    cache.set(key, 1).set('b', 2)
    thread = threading.Thread(target=lambda: cache.set('d', 4))
    key.evicted = evicted
    cache.set('c', 3)
    thread.join()
    is_ok(len(cache), 2, 'limited by max_keys')
    is_ok(cache.get('c'), 3, 'value of the first thread')
    is_ok(cache.get('d'), 4, 'value of the other thread')

with subtest('Fork while another thread evicts'):
    if not hasattr(os, 'fork'):
        plan(skip_all='no os.fork on this platform')

    evicting, forked = threading.Event(), threading.Event()

    def evicted():
        evicting.set()
        forked.wait()

    key = Key()
    cache = Pyjo.Cache.new(max_keys=1).set(key, 1)
    key.evicted = evicted
    thread = threading.Thread(target=lambda: cache.set('b', 2))
    thread.start()
    evicting.wait()
    with warnings.catch_warnings():
        # Python warns of a fork of a process with threads
        warnings.simplefilter('ignore', DeprecationWarning)
        pid = os.fork()
    if not pid:
        # A child that waits for the lock is killed
        signal.alarm(10)
        os._exit(0 if cache.set('c', 3).get('c') == 3 else 1)
    forked.set()
    thread.join()
    is_ok(os.waitpid(pid, 0)[1], 0, 'value cached in the child')
    is_ok(cache.get('b'), 2, 'value of the thread of the parent')

with subtest('Destructor of an evicted value that uses the cache'):

    class Value:
        def __del__(self):
            cache.set('deleted', 1)

    # The free-threaded Python destroys a value at once only in the thread that has made it
    def evict():
        cache.set('a', Value()).set('b', 2).set('c', 3)
        cache.max_keys = 1
        cache.set('d', 4)

    cache = Pyjo.Cache.new(max_keys=3)
    thread = threading.Thread(target=evict, daemon=True)
    thread.start()
    thread.join(10)
    ok(not thread.is_alive(), 'thread does not wait for itself')
    is_ok(len(cache), 1, 'limited by max_keys')

with subtest('Copies'):
    cache = Pyjo.Cache.new(max_keys=2).set('a', [1])
    for name, copied in {'deepcopy': copy.deepcopy(cache), 'pickle': pickle.loads(pickle.dumps(cache))}.items():
        is_ok(copied.max_keys, 2, f'max_keys of {name}')
        is_deeply_ok(copied.get('a'), [1], f'value of {name}')
        copied.set('b', 2)
        ok('b' not in cache, f'{name} has entries of its own')

done_testing()
