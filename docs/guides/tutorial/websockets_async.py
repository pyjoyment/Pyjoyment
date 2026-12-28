from Pyjoyment.Lite import *


@websocket('/echo')
async def echo(c):
    ws = c.accept(json=True)
    while (document := await ws.receive_p()) is not None:
        document['msg'] = f'echo: {document["msg"]}'
        await ws.send_p(document)


app.start()
