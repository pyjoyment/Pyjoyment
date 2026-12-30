"""
__DATA__

@@ index.html.ep
<!DOCTYPE html>
<html>
  <head><title>Chat</title></head>
  <body>
    <form><input name="prompt" autofocus> <button>Ask</button></form>
    <p id="answer"></p>
    <script>
      document.querySelector('form').addEventListener('submit', function (event) {
        event.preventDefault();
        const answer = document.getElementById('answer');
        const prompt = new URLSearchParams(new FormData(event.target));
        const events = new EventSource('<%= url_for('answer') %>?' + prompt);
        answer.textContent = '';

        // Append the text as it comes
        events.addEventListener('message', event => answer.append(event.data));

        // An EventSource opens its connection again at the end of a stream, unless it is closed
        events.addEventListener('done', () => events.close());
        events.addEventListener('failed', event => {
          answer.append(event.data);
          events.close();
        });
      });
    </script>
  </body>
</html>
"""

import Pyjo.Promise

from Pyjoyment.Lite import *


# The stream of a model of language, in the place of the one of an SDK
async def model(prompt):
    for word in ['You', 'have', 'asked:', *prompt.split()]:
        await Pyjo.Promise.timer(0.1)
        yield f'{word} '


# The events of the answer, with one of its end, or of an error
async def events(c, prompt):
    try:
        async for text in model(prompt):
            yield text
    except Exception as e:
        c.log().error(f'Model failed: {e}')
        yield {'type': 'failed', 'text': 'Please try again later.'}
    else:
        yield {'type': 'done', 'text': 'stop'}


# Template with browser-side code
get('/', 'index')


# EventSource for the answer, whose connection stays open while the model is silent
@get('/answer', {'heartbeat': 15})
async def answer(c):
    await c.stream_sse(events(c, c.param('prompt') or ''))


app.start()
