import Pyjoyment

from Pyjo.Test import *

import gc
import threading


# The threads of Pyjo.Server.Prethread render the templates of one application at the same time
def render_in_threads(app, template):
    global barrier
    results = {}

    def work(n):
        c = app.build_controller()
        c.stash(number=n)
        results[n] = str(c.render_to_string(inline=template))

    # The template is compiled first, in one thread
    work(0)

    barrier = threading.Barrier(2, timeout=10)
    threads = [threading.Thread(target=work, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    barrier = None
    return results


app = Pyjoyment.new()
app.log.level = 'fatal'
barrier = None


# Holds the render until the other thread is in the middle of its own
@app.helper('meet')
def meet(c):
    if barrier is not None:
        barrier.wait()
    return ''


@app.helper('number_of')
def number_of(c):
    return c.stash('number')


@app.helper('partial')
def partial(c):
    other = c.app.build_controller()
    other.stash(number=f'other {c.stash("number")}')
    return other.render_to_string(inline='<%= meet() %><%= number_of() %>\\')


template = '<%= meet() %><%= number_of() %> <%= c.stash("number") %><%= meet() %> <%= number_of() %>'
with subtest('Helpers of templates in threads'):
    is_deeply_ok(render_in_threads(app, template), {0: '0 0 0\n', 1: '1 1 1\n'}, 'controller of each thread')

with subtest('Another controller in the template of a thread'):
    template = '<%= meet() %><%= partial() %> <%= number_of() %>'
    is_deeply_ok(render_in_threads(app, template), {0: 'other 0 0\n', 1: 'other 1 1\n'}, 'controller of each render')

with subtest('Namespace of two applications'):
    apps = [Pyjoyment.new(), Pyjoyment.new()]
    for each in apps:
        each.log.level = 'fatal'
        each.plugin('EPRenderer', template={'namespace': 'Pyjoyment.Test.Namespace'})
    for n, each in enumerate(apps):
        c = each.build_controller()
        c.stash(number=n)
        is_ok(str(c.render_to_string(inline='<%= c.stash("number") %>')), f'{n}\n', 'right controller')

    # The first one goes away, with its names of the namespace
    del each, c
    apps.pop(0)
    gc.collect()
    c = apps[0].build_controller()
    c.stash(number=23)
    is_ok(str(c.render_to_string(inline='<%= c.stash("number") %>')), '23\n', 'right controller of the other one')

done_testing()
