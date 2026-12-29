import Pyjo.HTTP2.HPACK
import Pyjo.JSON
import Pyjo.UserAgent

from Pyjo.Test import *

import io
import os
import posixpath
import tarfile


# Not in Mojolicious: the corpus of hpack-test-case, of nghttp2, Go, Python, Node.js, Haskell and Swift NIO, from the
# archive of a commit on GitHub, as suites.md of the skill framework-tests says

if not (os.environ.get('TEST_ONLINE') or os.environ.get('TEST_ALL')):
    plan(skip_all='set TEST_ONLINE to enable this test (developer only!)')

COMMIT = '8a1406e7d14bfcb6c046021f13cc15cfb162726d'
URL = f'https://codeload.github.com/http2jp/hpack-test-case/tar.gz/{COMMIT}'

# The stories of each directory of the corpus, by the name of their file
stories = {}


@subtest('The corpus', reruns=2, reruns_delay=10)
def _():
    stories.clear()
    # A download that stalls, or goes on slowly, which no inactivity timeout ends, leaves time for the reruns within the 120
    # seconds that CI gives a script
    res = Pyjo.UserAgent.new(request_timeout=25).get(URL).result
    is_ok(res.code, 200, 'archive of the corpus')
    with tarfile.open(fileobj=io.BytesIO(res.body), mode='r:gz') as tar:
        for member in tar:
            directory, name = posixpath.split(member.name)
            if member.isfile() and name.startswith('story_') and name.endswith('.json'):
                file = tar.extractfile(member)
                if file is not None:
                    stories.setdefault(posixpath.basename(directory), {})[name] = Pyjo.JSON.decode_json(file.read())
    ok('raw-data' in stories and len(stories) > 10, 'stories of the implementations')


def header_list(case):
    return [next(iter(header.items())) for header in case['headers']]


# The cases of a story share the dynamic table of the decoder, whose size the story changes as SETTINGS would
for directory in sorted(stories):
    if directory == 'raw-data':
        continue

    with subtest(f'Decode {directory}'):
        for name, story in sorted(stories[directory].items()):
            decoder = Pyjo.HTTP2.HPACK.new()
            failed = None
            for case in story['cases']:
                if case.get('header_table_size') is not None:
                    decoder.max_table_size = case['header_table_size']
                if decoder.decode(bytes.fromhex(case['wire'])) != header_list(case):
                    failed = case['seqno']
                    break
            is_ok(failed, None, f'{name} of {len(story["cases"])} cases')

# The header lists of the stories, which the encoder writes and the decoder reads again, with Huffman and without
for huffman in (True, False):
    with subtest(f'Encode raw-data {"with" if huffman else "without"} Huffman'):
        for name, story in sorted(stories.get('raw-data', {}).items()):
            encoder, decoder = Pyjo.HTTP2.HPACK.new(huffman=huffman), Pyjo.HTTP2.HPACK.new()
            failed = None
            for case in story['cases']:
                headers = header_list(case)
                if decoder.decode(encoder.encode(headers)) != headers:
                    failed = case['seqno']
                    break
            is_ok(failed, None, f'{name} of {len(story["cases"])} cases')

done_testing()
