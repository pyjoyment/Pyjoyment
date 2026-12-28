"""
__DATA__

@@ page.html.ep
% if stash('user'):
Hello <%= name %>
% else:
Log in
% end

@@ helper.html.ep
<%= greeting() if callable(greeting) else greeting %>

@@ layout.html.ep
% layout('site')
<%= include('part') %>

@@ part.html.ep
% if stash('user'):
part of <%= name %>
% end

@@ layouts/site.html.ep
<%= f'{name}: ' if stash('user') else '' %><%= content() %>
"""

import Pyjo.Cache
import Pyjo.Template
import Pyjo.Test.Pyjo

from Pyjo.Test import *
from Pyjo.Util import md5_sum
from Pyjoyment.Lite import *


@app.helper('greeting')
def greeting(c):
    return 'helper'


@under('/')
def values(c):
    if user := c.param('user'):
        c.stash(user=1, name=user)
    if value := c.param('greeting'):
        c.stash(greeting=value)
    return True


get('/page')
get('/helper')
get('/layout')


@get('/inline')
def inline(c):
    c.render(inline="<%= name if stash('user') else 'nobody' %>")


@get('/missing')
def missing(c):
    c.render(inline='<%= name %>')


app.log.level = 'fatal'

t = Pyjo.Test.Pyjo.new()

# The template is cached by the first request, and each test is one of the orders of the requests
for title, path, plain, user in (
    ('Branch', '/page', 'Log in\n', 'Hello Sara\n'),
    ('Layout and include', '/layout', '\n\n', 'Sara: part of Sara\n\n\n'),
    ('Inline', '/inline', 'nobody\n', 'Sara\n'),
):
    with subtest(title):
        for first in (False, True):
            app.renderer.cache = Pyjo.Cache.new()
            for has in (first, not first, first):
                t.get_ok(f'{path}?user=Sara' if has else path).status_is(200)
                is_ok(t.tx.res.text.strip(), (user if has else plain).strip(), 'right content')

with subtest('Missing variable'):
    t.get_ok('/missing').status_is(500)
    t.get_ok('/missing?user=Sara').status_is(200).content_is('Sara\n')
    t.get_ok('/missing').status_is(500)

with subtest('Helper and a value of its name'):
    t.get_ok('/helper').status_is(200).content_is('helper\n')
    t.get_ok('/helper?greeting=value').status_is(200).content_is('value\n')
    t.get_ok('/helper').status_is(200).content_is('helper\n')

# As the first renders of a template in the threads of Pyjo.Server.Prethread
with subtest('Template that another thread is parsing'):
    template = '<%= greeting() %>!'
    other = Pyjo.Template.new(vars=True)
    app.renderer.cache.set(md5_sum(template.encode()), other)
    c = app.build_controller()
    is_ok(c.render_to_string(inline=template), 'helper!\n', 'right content')
    ok(other.compiled is None, 'template of the other thread is not used')
    ok(app.renderer.cache.get(md5_sum(template.encode())).compiled, 'compiled template is cached')

done_testing()
