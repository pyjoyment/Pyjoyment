from Pyjoyment.Lite import *


# WebSocket echo service
@websocket('/echo')
async def echo(c):
    ws = c.accept()
    while (msg := await ws.receive_p()) is not None:
        await ws.send_p(f'echo: {msg}')


app.start()
