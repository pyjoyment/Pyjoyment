import Pyjo.Promise

from Pyjoyment.Lite import *


# Wait 3 seconds before rendering a response
@get('/')
async def index(c):
    await Pyjo.Promise.timer(3)
    c.render(text='Delayed by 3 seconds!')


# Count to 5 in 1 second steps
@get('/count')
async def count(c):
    for i in range(1, 6):
        await c.write_chunk_p(f'{i}'.encode())
        await Pyjo.Promise.timer(1)
    c.finish()


app.start()
