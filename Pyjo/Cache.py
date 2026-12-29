"""
Pyjo.Cache - Naive in-memory cache
==================================
::

    from Pyjo.Cache import Cache

    cache = Cache(max_keys=50)
    cache.set('foo', 'bar')
    foo = cache.get('foo')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Cache

    cache = Pyjo.Cache.new(max_keys=50)
    cache.set('foo', 'bar')
    foo = cache.get('foo')

:mod:`Pyjo.Cache` is a naive in-memory cache with size limits. Recently used
entries are kept, and the oldest unused entries are removed first.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Cache <https://github.com/mojolicious/mojo/blob/v9.56/lib/Mojo/Cache.pm>`_
of Mojolicious 9.56.
"""

import Pyjo.Base

import builtins
import os
import threading

from collections.abc import Hashable
from typing import Any, Self


type Anything = builtins.object


# Not in Mojolicious: the threads of Pyjo.Server.Prethread share the caches of an application. All the caches have one
# lock, as an object with a lock of its own cannot be copied nor pickled. The thread that has it can take it again, as
# the destructor of an evicted value can use a cache
_lock = threading.RLock()


class Pyjo_Cache[K: Hashable, V](Pyjo.Base.object):
    """
    :mod:`Pyjo.Cache` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(self, max_keys: int = 100) -> None:
        """::

            cache = Pyjo.Cache.new()
            cache = Pyjo.Cache.new(max_keys=50)

        Construct a new :mod:`Pyjo.Cache` object.
        """
        self.max_keys = max_keys
        """::

            max = cache.max_keys
            cache.max_keys = 50

        Maximum number of cache keys, defaults to ``100``. Setting the value to
        ``0`` will disable caching.
        """

        # The order of the keys of a dict is the queue of Mojo, and an entry is the value, and if it has been used
        self._cache: dict[K, list[Any]] = {}

    # Not in Mojolicious: the protocol of a container
    def __contains__(self, key: Anything) -> bool:
        """::

            boolean = 'foo' in cache

        Check if a value is cached.
        """
        return key in self._cache

    # Not in Mojolicious: the protocol of a container
    def __len__(self) -> int:
        """::

            count = len(cache)

        Number of cached values.
        """
        return len(self._cache)

    def get(self, key: K) -> V | None:
        """::

            value = cache.get('foo')

        Get cached value.
        """
        if (entry := self._cache.get(key)) is None:
            return None
        entry[1] = True
        return entry[0]

    # The set() of Pyjo.Base sets attributes, the set() of Mojo caches a value
    def set(self, key: K, value: V) -> Self:  # pyright: ignore[reportIncompatibleMethodOverride]
        """::

            cache = cache.set('foo', 'bar')

        Set cached value.
        """
        if (max := self.max_keys) <= 0:
            return self

        cache = self._cache
        with _lock:
            # Replacing a value does not make the cache any larger
            if (entry := cache.get(key)) is not None:
                entry[0] = value
                return self

            # Entries used since the last eviction get a second chance, so popular ones survive many distinct keys
            while len(cache) >= max:
                entry = cache.pop(old := next(iter(cache)))
                if entry[1]:
                    entry[1] = False
                    cache[old] = entry
            cache[key] = [value, False]

        return self


# Not in Mojolicious: the thread that evicts entries during a fork is not in the child, where nothing would release its
# lock
def _after_fork_in_child() -> None:
    global _lock
    _lock = threading.RLock()


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_after_fork_in_child)

new = Pyjo_Cache.new
object = Pyjo_Cache
Cache = Pyjo_Cache
