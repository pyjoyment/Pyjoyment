import Pyjo.Promise

from Pyjoyment.Lite import *

import time


# EventSource for the current time
@get('/time')
async def current_time(c):
    while True:
        await c.write_sse_p({'type': 'time', 'text': str(int(time.time()))})
        await Pyjo.Promise.timer(1)


app.start()
