from Pyjoyment.Lite import *


# Count the octets of an upload as they arrive, without keeping them
@post('/upload', {'stream_request': True})
async def upload(c):
    size = 0
    async for chunk in c.req.content:
        size += len(chunk)
    c.render(text=f'{size} octets uploaded')


# Echo each chunk as it arrives, both ways at once on HTTP/2
@post('/echo', {'stream_request': True})
async def echo(c):
    async for chunk in c.req.content:
        c.write_chunk(chunk)
    c.write_chunk(b'')


app.start()
