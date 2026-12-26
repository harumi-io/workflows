"""Exercise the workflow's patch and follow-up logic without a live Vertex request."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import textwrap
from pathlib import Path
from unittest.mock import patch


workflow = Path(__file__).resolve().parents[1] / '.github/workflows/claude-code-review.yml'
step = workflow.read_text().split("python3 -I - <<'PY'\n", 1)[1].split('\n          PY', 1)[0]
script = compile(textwrap.dedent(step), str(workflow), 'exec')


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


response = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': 'Review text.'}]}}]}
with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
    git('init', '-q')
    git('config', 'user.email', 'test@example.com')
    git('config', 'user.name', 'Review test')
    tracked = Path('code.txt')
    tracked.write_text('base\n')
    git('add', 'code.txt')
    git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    tracked.write_text('first\n')
    git('commit', '-qam', 'first')
    first = git('rev-parse', 'HEAD')
    tracked.write_text('second\n')
    git('commit', '-qam', 'second')
    head = git('rev-parse', 'HEAD')
    env = {
        'RUNNER_TEMP': directory, 'HEAD_SHA': head, 'BASE_SHA': base,
        'PROMPT_FULL': 'Full criteria', 'PROMPT_SIMPLE': '', 'VERIFY_ONLY': 'true',
        'MAX_DIFF_BYTES': '100000', 'VERTEX_TOKEN': 'test',
    }
    comments = Path('review-comments.json')
    comments.write_text('[[]]')
    with patch.dict(os.environ, env), patch('urllib.request.urlopen') as request:
        request.side_effect = lambda *args, **kwargs: io.StringIO(json.dumps(response))
        exec(script, {})
        payload = json.loads(request.call_args.args[0].data)
        assert payload['generationConfig']['thinkingConfig']['thinkingLevel'] == 'HIGH'
        assert '-base' in payload['contents'][0]['parts'][0]['text']
        assert f'<!-- gemini-review: {head} -->' in Path('gemini-review.md').read_text()

        comments.write_text(json.dumps([[{
            'user': {'login': 'github-actions[bot]'},
            'body': f'Earlier finding.\n<!-- gemini-review: {first} -->',
        }]]))
        exec(script, {})
        payload = json.loads(request.call_args.args[0].data)
        assert payload['generationConfig']['thinkingConfig']['thinkingLevel'] == 'LOW'
        context = payload['contents'][0]['parts'][0]['text']
        assert 'Earlier finding.' in context and '-first' in context and '-base' not in context

        with patch.dict(os.environ, {'VERIFY_ONLY': 'false', 'PROMPT_SIMPLE': 'Changes since {LAST_COMMIT}'}):
            exec(script, {})
        payload = json.loads(request.call_args.args[0].data)
        assert f'Changes since {first}' in payload['systemInstruction']['parts'][0]['text']

        comments.write_text(json.dumps([[{
            'user': {'login': 'github-actions[bot]'},
            'body': f"Earlier finding.\n<!-- gemini-review: {'a' * 40} -->",
        }]]))
        with patch.dict(os.environ, {'MAX_DIFF_BYTES': '50'}):
            exec(script, {})
        payload = json.loads(request.call_args.args[0].data)
        assert 'Full criteria' in payload['systemInstruction']['parts'][0]['text']
        assert 'Patch (truncated):' in payload['contents'][0]['parts'][0]['text']
        assert 'omitted portion was not reviewed' in Path('gemini-review.md').read_text()

        blocked = {'candidates': [], 'promptFeedback': {'blockReason': 'SAFETY'}}
        request.side_effect = lambda *args, **kwargs: io.StringIO(json.dumps(blocked))
        try:
            exec(script, {})
        except RuntimeError as error:
            assert 'finish reason: SAFETY' in str(error)
        else:
            raise AssertionError('Blocked reviews must fail with the Vertex block reason')
