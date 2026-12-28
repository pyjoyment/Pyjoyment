from Pyjoyment.Lite import *


@get('/')
async def index(c):
    body = b'Hello World!'
    c.res.headers.content_length = len(body)
    for i in range(len(body)):
        await c.write_p(body[i : i + 1])


app.start()
