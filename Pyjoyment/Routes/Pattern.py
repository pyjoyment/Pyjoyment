"""
Pyjoyment.Routes.Pattern - Route pattern
========================================
::

    from Pyjoyment.Routes.Pattern import Pattern

    # Create pattern
    pattern = Pattern('/test/:name')

    # Or import the module, as in Google Python Style Guide

    import Pyjoyment.Routes.Pattern

    # Create pattern
    pattern = Pyjoyment.Routes.Pattern.new('/test/:name')

    # Match routes
    captures = pattern.match('/test/sebastian')
    print(captures['name'])

:mod:`Pyjoyment.Routes.Pattern` is the core of :mod:`Pyjoyment.Routes`.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojolicious::Routes::Pattern
<https://github.com/mojolicious/mojo/blob/v9.58/lib/Mojolicious/Routes/Pattern.pm>`_ of Mojolicious 9.58.
"""

import Pyjo.Base

import re

from typing import Any, Self


# A constraint is a regular expression, as a string or compiled, a list of alternatives, or for the format True to
# detect any and False to detect none
type Constraint = str | re.Pattern[str] | list[str] | bool

# A token of the tree is a list of its kind and its values, which the tokenizer changes as it reads the characters:
# ['text', '/foo'], ['slash'] or ['placeholder', [name, type], 'relaxed' | 'wildcard']
type Token = list[Any]


# Unlike Mojolicious: a standard placeholder is a character of its own until the pattern is whole, so that the regular
# expression of a constraint, which can look like one, is left alone
_STANDARD = '\0'

# Not in Mojolicious: the characters of relaxed and wildcard placeholders
_RELAXED = '\1'
_WILDCARD = '\2'

# The characters that a placeholder does not match
_EXCLUDED = {_STANDARD: '/.', _RELAXED: '/', _WILDCARD: ''}

# Successive placeholders up to the end of the pattern, or within a part of the path, with the text that follows each
_PLACEHOLDER_RE = re.compile(r'([\0-\2])(\??)((?:[^\0-\2\\()\[\]{}|?*+^$.]|\\.)*)', re.DOTALL)
_TAIL_RE = re.compile(rf'(?:{_PLACEHOLDER_RE.pattern}){{2,}}\Z', re.DOTALL)
_PART_RE = re.compile(r'(?:[\0\1]\??(?:[^\0-\2\\/()\[\]{}|?*+^$.]|\\.)*){2,}(?=/|\(\?:/|\)|\Z)', re.DOTALL)

# Successive standard placeholders, and the text that follows a custom one
_SUCCESSIVE_RE = re.compile(r'(?:\0\??(?:[^\0\\/.()\[\]{}|?*+^$]|\\[^.])*){2,}', re.DOTALL)
_CUSTOM_TEXT_RE = re.compile(r'\??(?:[^\0\\/.()\[\]{}|?*+^$]|\\[^.])*', re.DOTALL)

# The groups of a regular expression, next to the escaped characters and the character classes, which can look like one
_CLASS_RE = r'\\.|\[\^?\]?(?:\\.|[^\]\\])*\]'
_GROUP_RE = re.compile(rf'{_CLASS_RE}|\((?!\?)|\(\?P<\w+>', re.DOTALL)
_CHAR_RE = re.compile(rf'{_CLASS_RE}|[^()|?*+{{}}^$]', re.DOTALL)


class Pyjoyment_Routes_Pattern(Pyjo.Base.object):
    """
    :mod:`Pyjoyment.Routes.Pattern` inherits all methods from :mod:`Pyjo.Base`
    and implements the following new ones.
    """

    def __init__(self, pattern: str | None = None, /, **constraints: Constraint) -> None:
        """::

            pattern = Pyjoyment.Routes.Pattern.new()
            pattern = Pyjoyment.Routes.Pattern.new('/users/:id')
            pattern = Pyjoyment.Routes.Pattern.new('/user/:id', id=re.compile(r'\\d+'))
            pattern = Pyjoyment.Routes.Pattern.new(format=['json', 'yaml'])

        Construct a new :mod:`Pyjoyment.Routes.Pattern` object and
        :meth:`parse` pattern if necessary.
        """
        self.constraints: dict[str, Constraint] = {}
        """::

            constraints = pattern.constraints
            pattern.constraints = {'foo': re.compile(r'\\w+')}

        Regular expression constraints.
        """

        self.defaults: dict[str, Any] = {}
        """::

            defaults = pattern.defaults
            pattern.defaults = {'foo': 'bar'}

        Default parameters.
        """

        self.placeholder_start = ':'
        """::

            start = pattern.placeholder_start
            pattern.placeholder_start = ':'

        Character indicating a placeholder, defaults to ``:``.
        """

        self.placeholders: list[str] = []
        """::

            placeholders = pattern.placeholders
            pattern.placeholders = ['foo', 'bar']

        Placeholder names.
        """

        self.quote_end = '>'
        """::

            end = pattern.quote_end
            pattern.quote_end = '}'

        Character indicating the end of a quoted placeholder, defaults to ``>``.
        """

        self.quote_start = '<'
        """::

            start = pattern.quote_start
            pattern.quote_start = '{'

        Character indicating the start of a quoted placeholder, defaults to
        ``<``.
        """

        self.regex: re.Pattern[str] | None = None
        """::

            regex = pattern.regex
            pattern.regex = regex

        Pattern in compiled regular expression form.
        """

        self.relaxed_start = '#'
        """::

            start = pattern.relaxed_start
            pattern.relaxed_start = '*'

        Character indicating a relaxed placeholder, defaults to ``#``.
        """

        self.tree: list[Token] = []
        """::

            tree = pattern.tree
            pattern.tree = [['text', '/foo']]

        Pattern in parsed form. Note that this structure should only be used
        very carefully since it is very dynamic.
        """

        self.type_start = ':'
        """::

            start = pattern.type_start
            pattern.type_start = '|'

        Character indicating the start of a placeholder type, defaults to ``:``.
        """

        self.types: dict[str, Constraint] = {}
        """::

            types = pattern.types
            pattern.types = {'int': re.compile(r'[0-9]+')}

        Placeholder types.
        """

        self.unparsed: str | None = None
        """::

            unparsed = pattern.unparsed
            pattern.unparsed = '/:foo/:bar'

        Raw unparsed pattern.
        """

        self.wildcard_start = '*'
        """::

            start = pattern.wildcard_start
            pattern.wildcard_start = '*'

        Character indicating the start of a wildcard placeholder, defaults to
        ``*``.
        """

        # The regex that _compile made, which tells a custom one apart
        self._compiled: re.Pattern[str] | None = None

        if pattern is not None or constraints:
            self.parse(pattern, **constraints)

    def match(self, path: str, detect: bool = False) -> dict[str, Any] | None:
        """::

            captures = pattern.match('/foo/bar')
            captures = pattern.match('/foo/bar', True)

        Match pattern against entire path, format detection is disabled by
        default.
        """
        if (result := self.match_partial(path, detect)) is None:
            return None
        captures, path = result
        # Unlike Mojolicious: a rest of "0" is no match, which Mojo's !$path takes for an empty one, as 0 is false
        return captures if not path or path == '/' else None

    def match_partial(self, path: str, detect: bool = False) -> tuple[dict[str, Any], str] | None:
        """::

            captures, path = pattern.match_partial(path)
            captures, path = pattern.match_partial(path, True)

        Match pattern against path and return the captures with the rest of the
        path, without the matching parts, format detection is disabled by
        default.
        """
        # Compile on demand
        if (regex := self.regex) is None:
            regex = self._compile(detect)

        if (m := regex.match(path)) is None:
            return None
        groups = list(m.groups())
        captures = {**self.defaults}
        for placeholder in [*self.placeholders, 'format']:
            if not groups:
                break
            if (capture := groups.pop(0)) is not None:
                captures[placeholder] = capture

        return captures, path[m.end() :]

    def parse(self, pattern: str | None = None, /, **constraints: Constraint) -> Self:
        """::

            pattern = pattern.parse('/user/:id')
            pattern = pattern.parse('/user/:id', id=re.compile(r'\\d+'))
            pattern = pattern.parse(format=['json', 'yaml'])

        Parse pattern.
        """
        pattern = re.sub(r'^/*|/+', '/', pattern if pattern is not None else '/')
        self.constraints = constraints
        if pattern == '/':
            return self

        return self._tokenize(re.sub(r'/$', '', pattern, count=1))

    def render(self, values: dict[str, Any] | None = None, endpoint: bool = False) -> str:
        """::

            path = pattern.render({'id': 24})
            path = pattern.render({'id': 24}, True)

        Render pattern into a path with parameters, format rendering is
        disabled by default. ::

            # "/test/a%2Fb"
            Pyjoyment.Routes.Pattern.new('/test/:id').render({'id': 'a/b'})
        """
        values = values if values is not None else {}

        # Placeholders can only be optional without a format
        optional = not (format := values.get('format'))

        parts: list[str] = []
        for token in reversed(self.tree):
            op = token[0]
            part = ''

            # Text
            if op == 'text':
                part, optional = token[1], False

            # Slash
            elif op == 'slash':
                if not optional:
                    part = '/'

            # Placeholder
            else:
                name = token[1][0]
                default = self.defaults.get(name)
                value = values.get(name)
                part = str(value if value is not None else default if default is not None else '')
                if default is None or str(default) != part:
                    optional = False
                elif optional:
                    part = ''

                # Only wildcard placeholders can contain more than one path segment
                part = part.replace('%', '%25')
                if len(token) < 3 or token[2] != 'wildcard':
                    part = part.replace('/', '%2F')

            parts.append(part)

        # Format can be optional
        path = ''.join(reversed(parts))
        return f'{path}.{format}' if endpoint and format else path

    def _compile(self, detect: bool) -> re.Pattern[str]:
        constraints = self.constraints
        defaults = self.defaults
        types = self.types

        block = regex = ''
        optional = True
        for token in reversed(self.tree):
            op = token[0]
            part = ''

            # Text
            if op == 'text':
                part, optional = re.escape(token[1]), False

            # Slash
            elif op == 'slash':
                regex = (f'(?:/{block})?' if optional else f'/{block}') + regex
                block, optional = '', True
                continue

            # Placeholder
            else:
                value: list[str] = token[1]
                if len(value) > 1:
                    part = _compile_req(types.get(value[1], '?!'))
                else:
                    type = token[2] if len(token) > 2 else None
                    part = (_RELAXED if type == 'relaxed' else _WILDCARD) if type else _STANDARD

                # Custom regex
                if c := constraints.get(value[0]):
                    part = _compile_req(c)

                # Optional placeholder
                if value[0] in defaults:
                    part += '?'
                else:
                    optional = False

            block = part + block

        # Not rooted with a slash
        if block:
            regex = block + regex

        # Not in Mojolicious: relaxed and wildcard placeholders can end in many places
        format = constraints.get('format') if detect else None
        regex = _compile_relaxed(regex, format, 'format' in defaults)

        # Successive standard placeholders can only end in one place, so backtracking would be a waste of time
        custom = [_compile_req(c) for c in [*types.values(), *constraints.values()] if not isinstance(c, bool)]
        end = _compile_format(format, 'format' in defaults)

        def successive(m: re.Match[str]) -> str:
            ahead = _compile_ahead(regex[m.end() :], custom, end)
            return m[0] if ahead is None else _compile_successive(m[0], f's{m.start()}', ahead)

        regex = _SUCCESSIVE_RE.sub(successive, regex).replace(_STANDARD, '([^/.]+)')

        # Format
        regex += end

        self.regex = self._compiled = re.compile(f'^{regex}', re.DOTALL)
        return self.regex

    def _tokenize(self, pattern: str) -> Self:
        placeholders = self.placeholders
        type_start = self.type_start
        quote_end = self.quote_end
        quote_start = self.quote_start
        start = self.placeholder_start
        relaxed = self.relaxed_start
        wildcard = self.wildcard_start

        tree: list[Token] = []
        spec = more = 0
        for char in pattern:
            # Quoted
            if char == quote_start:
                spec += 1
                tree.append(['placeholder', ''])
            elif char == quote_end:
                spec = more = 0

            # Placeholder
            elif not more and char == start:
                if not spec:
                    tree.append(['placeholder', ''])
                spec += 1

            # Relaxed or wildcard (upgrade when quoted)
            elif not more and char in (relaxed, wildcard):
                if not spec:
                    tree.append(['placeholder', ''])
                spec += 1
                tree[-1][2:] = ['relaxed' if char == relaxed else 'wildcard']

            # Slash
            elif char == '/':
                tree.append(['slash'])
                spec = more = 0

            # Placeholder
            elif spec:
                more += 1
                tree[-1][1] += char

            # Text (optimize slash+text and *+text+slash+text)
            elif tree and tree[-1][0] == 'text':
                tree[-1][-1] += char
            elif len(tree) == 1 and tree[-1][0] == 'slash':
                tree = [['text', f'/{char}']]
            elif len(tree) > 1 and tree[-2][0] == 'text' and tree[-1][0] == 'slash':
                tree.pop()
                tree[-1][-1] += f'/{char}'
            else:
                tree.append(['text', char])

        # Placeholder types
        for token in reversed(tree):
            if token[0] != 'placeholder':
                continue
            m = re.match(rf'^(.+){re.escape(type_start)}(.+)$', token[1])
            token[1] = [m[1], m[2]] if m else [token[1]]
            placeholders.insert(0, token[1][0])

        self.unparsed = pattern
        self.tree = tree
        return self


# What has to match after successive standard placeholders, as the rest of the pattern that follows them starts with it,
# or None if they can end in more than one place
# Unlike Mojolicious: the end is checked with everything that can tell it from another one, as the text after a custom
# placeholder, the format, or all of the rest if a custom placeholder can match the separator that follows it, so that no
# path that matches without this check is rejected
def _compile_ahead(rest: str, custom: list[str], format: str) -> str | None:
    ahead = ''
    reqs: list[str] = []
    while req := next((c for c in custom if rest.startswith(c)), None):
        text = _CUSTOM_TEXT_RE.match(rest, len(req))
        assert text is not None
        ahead += req + text[0]
        reqs.append(req)
        rest = rest[text.end() :]

    # The end of what is optional, after which everything is
    rest = re.sub(r'^\)\?', '', rest)
    separator = re.match(r'/|\\\.', rest)
    optional = not rest or rest.startswith('(?:/')
    if not reqs:
        return '' if separator or optional else None

    if separator and not any(_can_match(req, separator[0][-1]) for req in reqs):
        ahead += separator[0]
    elif optional and not (rest and format):
        ahead += format
    elif optional and not any(_can_match(req, '/') for req in [*reqs, format.replace('/?', '', 1)]):
        ahead += f'(?:/|{format})'
    else:
        ahead += rest.replace(_STANDARD, '(?:[^/.]+)') + format
    return _compile_uncaptured(ahead)


def _compile_format(format: Constraint | None, has_default: bool, group: str = '(') -> str:
    # No regex
    if not format:
        return ''

    # Default regex
    if format is True:
        return rf'/?(?:\.{group}[^/]++))?$'

    # Compile custom regex
    regex = rf'\.{group}{_compile_req(format)[1:]}'
    return f'/?(?:{regex})?$' if has_default else f'/?{regex}$'


# Not in Mojolicious: only try to end a placeholder where everything after it can still match, as each of the relaxed and
# wildcard placeholders can end at any separator, and a path that does not match would take a time that is a power of
# their number
def _compile_relaxed(regex: str, format: Constraint | None, has_default: bool) -> str:
    # What has to match after the last placeholder, without its group, or None if a custom regex has groups of its own,
    # which would become captures
    end = _compile_format(format, has_default, '(?:')
    if re.compile(end).groups:
        end = None

    # A custom format can match a slash
    slash = isinstance(format, (str, re.Pattern)) or (isinstance(format, list) and '/' in ''.join(map(str, format)))

    def tail(m: re.Match[str]) -> str:
        return m[0] if end is None else _compile_run(m[0], f't{m.start()}', end)

    def part(m: re.Match[str]) -> str:
        # Only a slash can follow a part, unless everything after it is optional, or a format that starts in it
        rest = re.sub(r'^\)\?', '', regex[m.end() :])
        if rest.startswith('/'):
            return _compile_run(m[0], f'p{m.start()}', '(?=/)')
        if end is None or (rest and slash):
            return m[0]
        return _compile_run(m[0], f'p{m.start()}', f'(?=/|{end})' if rest and end else end)

    regex = _TAIL_RE.sub(tail, regex)
    regex = _PART_RE.sub(part, regex)
    return regex.replace(_RELAXED, '([^/]+)').replace(_WILDCARD, '(.+)')


# Like _compile_successive, for placeholders of different kinds, and with what has to match after them
def _compile_run(run: str, prefix: str, end: str) -> str:
    placeholders = [(m[1], m[2], m[3]) for m in _PLACEHOLDER_RE.finditer(run)]

    # A placeholder has only one end if it cannot match the text that follows it, or if nothing follows it
    ambiguous = [
        kind for kind, _, text in placeholders if not any(char in _EXCLUDED[kind] for char in text.replace('\\', ''))
    ]
    if not end and not placeholders[-1][2]:
        ambiguous.pop()
    if len(ambiguous) < 2 or all(kind == _STANDARD for kind, *_ in placeholders):
        return run

    regex = again = ''
    rest: list[tuple[str, str]] = []
    for num, (kind, optional, text) in reversed([*enumerate(placeholders)]):
        name = f'{prefix}_{num}'
        chars = f'[^{_EXCLUDED[kind]}]' if _EXCLUDED[kind] else '.'
        last = not rest
        following = ''.join(check for _, check in rest)
        regex = f'(?P<{name}>{chars}+){optional}{text}' + (end if last else f'(?={following})') + regex
        again = (f'(?({name})(?P={name}))' if optional else f'(?P={name})') + text + again

        # The first end of a placeholder leaves the most to the ones after it, so there is no need to try another one,
        # unless one of them matches fewer characters, and is stopped by a character that a later end would skip
        follow = ''
        inner = rest[0][0] if rest else kind
        while rest and len(_EXCLUDED[rest[0][0]]) > len(_EXCLUDED[kind]):
            follow += rest.pop(0)[1]
        check = f'{chars}{"*" if optional else "+"}{"" if last else "?"}{text}{end if last else ""}'
        if follow:
            # It would be stopped again by the same character from every end ahead of it, so continue after it
            stop = _EXCLUDED[inner].replace(_EXCLUDED[kind], '')
            if not any(char in _EXCLUDED[inner] for char in text):
                check = f'(?>{check})(?:(?!{follow})[^{_EXCLUDED[inner]}]*+[{stop}]{chars}*?{text})*+'
            check += follow
        rest.insert(0, (kind, f'(?>{check})'))

    return f'(?={"".join(check for _, check in rest)})(?={regex}){again}'


def _compile_req(req: Constraint) -> str:
    if isinstance(req, list):
        return '(' + '|'.join(re.escape(alternative) for alternative in sorted(map(str, req), reverse=True)) + ')'
    if isinstance(req, re.Pattern):
        return f'({_regex_source(req)})'
    return f'({req})'


def _compile_successive(successive: str, prefix: str, ahead: str) -> str:
    # Only try to find the end of a placeholder if everything after it can still match
    # Unlike Mojolicious: a lookahead, whose groups are matched again after it, as PyPy loses the groups of an atomic one
    regex = rest = again = ''
    for num, part in enumerate(reversed(re.findall(r'\0[^\0]*', successive))):
        name = f'{prefix}_{num}'
        optional = part[1:2] == '?'
        text = part[2:] if optional else part[1:]

        # The last placeholder has to be followed by the one of another kind
        follow = f'(?={ahead})' if ahead and num == 0 else f'(?={rest})' if num > 1 else ''
        regex = f'(?P<{name}>[^/.]+)' + part[1:] + follow + regex
        again = (f'(?({name})(?P={name}))' if optional else f'(?P={name})') + text + again
        rest = f'(?>[^/.]{"*" if optional else "+"}?{text}{follow if num == 0 else ""}){rest}'

    # What follows can be expensive to match, so make sure there is an end at all
    return (f'(?={rest})' if ahead else '') + f'(?={regex}){again}'


# If a regular expression has a part that can match the character, or one that is not known
def _can_match(regex: str, char: str) -> bool:
    for part in _CHAR_RE.findall(regex):
        try:
            if part[1:].isdigit() or re.fullmatch(part, char, re.DOTALL):
                return True
        except re.error:
            return True
    return False


# The regular expression without the groups that capture, or None if it needs them
def _compile_uncaptured(regex: str) -> str | None:
    uncaptured = _GROUP_RE.sub(lambda m: '(?:' if m[0][0] == '(' else m[0], regex)
    try:
        return None if re.compile(uncaptured).groups else uncaptured
    except re.error:
        return None


# The source of a compiled regular expression with its flags, as Perl stringifies a qr// with (?^flags:...)
def _regex_source(regex: re.Pattern[str]) -> str:
    flags = ''.join(flag for flag, value in (('i', re.I), ('m', re.M), ('s', re.S), ('x', re.X)) if regex.flags & value)
    return f'(?{flags}:{regex.pattern})' if flags else regex.pattern


new = Pyjoyment_Routes_Pattern.new
object = Pyjoyment_Routes_Pattern
Pattern = Pyjoyment_Routes_Pattern
