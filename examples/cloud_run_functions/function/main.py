# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjoyment"]
# ///
import Pyjo.Promise

from Pyjoyment.Lite import *

import os
import platform


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on Cloud Run functions!')


# The Python that the build has chosen, the function and the revision that answers, and the URL that the client requested
@get('/function')
def function(c):
    c.render(
        json={
            'version': platform.python_version(),
            'target': os.environ.get('FUNCTION_TARGET'),
            'revision': os.environ.get('K_REVISION'),
            'url': str(c.url_for('current').to_abs()),
        }
    )


@post('/echo')
def echo(c):
    c.render(json=c.req.json())


# An action that waits, in the event loop of the thread of its request
@get('/later')
async def later(c):
    await Pyjo.Promise.timer(0.25)
    c.render(text='Hello later!')


# The WSGI application with PYJO_WSGI=1, or the commands of the script
application = app.start()


# The function of Functions Framework: Flask takes a WSGI application as a response too, and gives it the request
def hello(request):
    return application
