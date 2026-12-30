# Sphinx configuration: https://www.sphinx-doc.org/en/master/usage/configuration.html

import builtins
import functools
import glob
import importlib.util
import inspect
import os
import re
import subprocess
import sys
import tomllib

from docutils import nodes
from sphinx import addnodes
from sphinx.util import logging


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

# The modules are documented from the source tree, not from an installed package
sys.path.insert(0, ROOT)

with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as f:
    PROJECT = tomllib.load(f)['project']

project = PROJECT['name']
author = ', '.join(a['name'] for a in PROJECT['authors'])
copyright = f'2014-2026, {author}'
version = release = PROJECT['version']

# The diagrams of the guides, which mermaid.js renders in the browser
extensions = ['sphinx.ext.autodoc', 'sphinx.ext.linkcode', 'sphinxcontrib.mermaid']

# The trees of files and processes are treeView-beta, which mermaid.js has since 11.16, newer than the one that
# sphinxcontrib-mermaid loads by default
mermaid_version = '11.17.2'

# A tree has the width of its text, as the text of the page, not the width of the page, and a sequence names its
# participants once, above it
mermaid_init_config = {
    'startOnLoad': False,
    'treeView': {'useMaxWidth': False},
    'sequence': {'mirrorActors': False},
}

# The template of llms.txt
templates_path = ['_templates']

# A diagram has its own size, where sphinxcontrib-mermaid makes each one 500 pixels high
html_static_path = ['_static']
html_css_files = ['mermaid.css']

# The commit that the links to the source point to: the one that Read the Docs builds, or the one of the checkout
COMMIT = (
    os.environ.get('READTHEDOCS_GIT_COMMIT_HASH')
    or subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    or 'main'
)

SOURCE = f'https://github.com/pyjoyment/Pyjoyment/blob/{COMMIT}'
RAW_SOURCE = f'https://raw.githubusercontent.com/pyjoyment/Pyjoyment/{COMMIT}'

LOGGER = logging.getLogger(__name__)


# The link [source] of a class, a function or a method goes to the lines of its source on GitHub; an object without
# source of its own, as a constant or a descriptor that a loop makes, has none
def linkcode_resolve(domain, info):
    if domain != 'py' or not info['module']:
        return None
    obj = sys.modules.get(info['module'])
    for part in info['fullname'].split('.'):
        obj = getattr(obj, part, None)
    if isinstance(obj, property):
        obj = obj.fget
    elif isinstance(obj, functools.cached_property):
        obj = obj.func
    try:
        obj = inspect.unwrap(obj)
        path = inspect.getsourcefile(obj)
        lines, start = inspect.getsourcelines(obj)
    except (TypeError, OSError, ValueError):
        return None
    if not path or not os.path.abspath(path).startswith(ROOT + os.sep):
        return None
    file = os.path.relpath(path, ROOT).replace(os.sep, '/')
    return f'{SOURCE}/{file}#L{start}-L{start + len(lines) - 1}'


# A function or a method under a second name, as `raise_` of `throw`, is an alias
# that the documentation of the first one names, so it is not documented twice:
# its own name is public and finds the same object. So is a class under a second
# name, as `object` and `Path` of `Pyjo_Path`, which each module has; as targets
# named `object`, those aliases would also make the `object` type in annotations
# ambiguous.
def skip_alias(app, what, name, obj, skip, options):
    canonical = getattr(obj, '__name__', name)
    if isinstance(obj, type):
        return True if canonical != name else None
    if canonical == name or canonical.startswith('_'):
        return None
    found = sys.modules.get(getattr(obj, '__module__', None) or '')
    for part in getattr(obj, '__qualname__', '').split('.'):
        found = getattr(found, part, None)
    return True if found is obj else None


# A builtin type of an annotation, as `type` of `type[C]`, is no link: without the
# inventory of Python, its target would be a name of the API, as the method `type`
# of Pyjo.DOM or the attribute `type` of Pyjo.HTTP2.Frame, wrong for one of them
# and ambiguous for two
BUILTINS = {name for name, value in vars(builtins).items() if isinstance(value, type)}


def unlink_builtins(app, doctree):
    for node in list(doctree.findall(lambda node: node.tagname == 'pending_xref')):
        if node.get('refdomain') == 'py' and node.get('reftype') == 'class' and node.get('reftarget') in BUILTINS:
            node.replace_self(node.children)


# An annotation that autodoc cannot evaluate, as 'Pyjo.DOM.object' of a module that
# imports Pyjo.DOM for type checkers only, keeps its text, where `object` is the
# alias of the class that skip_alias leaves out, which has no target: it links to
# the class itself. An annotation that autodoc evaluates names the class already.
def link_object(app, env, node, contnode):
    target = node.get('reftarget', '')
    if node.get('refdomain') != 'py' or not target.endswith('.object'):
        return None
    try:
        cls = importlib.import_module(target.removesuffix('.object')).object
    except (ImportError, AttributeError):
        return None
    if not isinstance(cls, type):
        return None
    target = f'{cls.__module__}.{cls.__qualname__}'
    return env.domains['py'].resolve_xref(env, node['refdoc'], app.builder, node['reftype'], target, node, contnode)


# The attribute `__weakref__` that Python makes for a class without `__slots__`
# is not an API of the class, but `:special-members:` without a list documents it
def skip_weakref(app, what, name, obj, skip, options):
    return True if name == '__weakref__' else None


# The link "Page source" goes to the file on GitHub: the module of a page of the
# API, whose source only names it, or the page itself, rendered, where the theme
# links to its text in _sources
def source_link(app, pagename, templatename, context, doctree):
    if not context.get('sourcename'):
        return
    path = app.env.doc2path(pagename)
    automodule = re.search(r'^\.\. automodule:: (\S+)', path.read_text('UTF-8'), re.M)
    if automodule:
        path = importlib.util.find_spec(automodule.group(1)).origin
    url = f'{SOURCE}/{os.path.relpath(path, ROOT).replace(os.sep, "/")}'
    pathto, sources = context['pathto'], '_sources/' + context['sourcename']
    context['pathto'] = lambda uri, *args, **kwargs: url if uri == sources else pathto(uri, *args, **kwargs)


# The index of the documentation for language models, https://llmstxt.org, which
# Read the Docs serves at the root of the domain from the default version, so its
# links are absolute. Its text is in _templates/llms.txt, and the lists come from
# the pages, so that a new guide, module or skill is in it; a page without a link
# or a description is a warning, which fails the build.
def write_llms_txt(app):
    env, builder = app.env, app.builder
    base = (os.environ.get('READTHEDOCS_CANONICAL_URL') or 'https://pyjoyment.readthedocs.io/en/stable/').rstrip('/')
    linked = {'index', 'api/index'}

    def url(page):
        linked.add(page)
        return f'{base}/{builder.get_target_uri(page)}'

    def entry(title, url, description):
        if not description:
            LOGGER.warning('llms.txt: no description of %s', title)
        return {'title': title, 'url': url, 'description': description.rstrip('.')}

    # The descriptions of the guides are those of the list of guides/index.rst
    descriptions = {}
    for item in env.get_doctree('guides/index').findall(nodes.definition_list_item):
        term, definition = item[0], item[-1]
        for link in term.findall(addnodes.pending_xref):
            if link['reftype'] == 'doc':
                descriptions[f'guides/{link["reftarget"]}'] = ' '.join(definition.astext().split())
    guides = [
        entry(env.titles[page].astext(), url(page), descriptions.get(page, ''))
        for page in env.toctree_includes['guides/index']
    ]

    # The title of a module is its name and its description, as "Pyjo.URL - Uniform Resource Locator"
    modules = []
    for page in env.toctree_includes['api/index']:
        name, _, description = env.titles[page].astext().partition(' - ')
        modules.append(entry(name, url(page), description))

    # The first sentence of the description of a skill says what it is for, the others when an agent loads it
    skills = []
    for path in sorted(glob.glob(os.path.join(ROOT, 'plugins/pyjoyment/skills/*/SKILL.md'))):
        with open(path, encoding='UTF-8') as f:
            description = re.search(r'^description: (.+?\.)(?: |$)', f.read(), re.M)
        file = os.path.relpath(path, ROOT).replace(os.sep, '/')
        name = os.path.basename(os.path.dirname(path))
        skills.append(entry(name, f'{RAW_SOURCE}/{file}', description.group(1) if description else ''))

    text = (
        builder.templates.environment.overlay(trim_blocks=True)
        .get_template('llms.txt')
        .render(project=project, release=release, url=url, guides=guides, skills=skills, modules=modules)
    )
    for page in sorted(env.found_docs - linked):
        LOGGER.warning('llms.txt: no link to the page', location=page)
    with open(os.path.join(app.outdir, 'llms.txt'), 'w', encoding='UTF-8', newline='\n') as f:
        f.write(text)
    return []


def setup(app):
    app.connect('html-collect-pages', write_llms_txt)
    app.connect('doctree-read', unlink_builtins)
    app.connect('missing-reference', link_object)
    app.connect('autodoc-skip-member', skip_alias)
    app.connect('autodoc-skip-member', skip_weakref)
    app.connect('html-page-context', source_link)


# The table of contents lists the pages, not the classes and functions that
# autodoc documents on them.
toc_object_entries = False

exclude_patterns = ['_build']

html_theme = 'alabaster'
html_theme_options = {
    'github_user': 'pyjoyment',
    'github_repo': 'Pyjoyment',
    'show_powered_by': False,
    # The sans-serif font of the system, where Alabaster has Georgia
    'font_family': "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
    'head_font_family': "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
}
