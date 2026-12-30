"""Stateless native audio reader for Hermes requests."""


import base64
import json
import math
from pathlib import Path
import subprocess


def is_boundary(item, chat):
    if item.get('status') not in (None, 'completed'):
        return False
    if chat and item.get('role') == 'assistant' and item.get('phase') != 'commentary':
        calls = item.get('tool_calls')
        if isinstance(calls, list) and any(
            isinstance(c, dict) and c.get('id') and isinstance(c.get('function'), dict)
            and c['function'].get('name') for c in calls
        ):
            return True
    if not chat and item.get('type') == 'function_call':
        return bool(item.get('call_id') and item.get('name'))
    return (item.get('role') == 'assistant' and bool(item.get('content'))
            and item.get('phase') != 'commentary')


def filter_request(request, api_mode=None, **kwargs):
    chat = api_mode == 'chat_completions'
    if not chat and api_mode not in ('codex_responses', 'responses'):
        return None
    field = 'messages' if chat else 'input'
    items = request.get(field)
    if not isinstance(items, list):
        return None
    boundary = next((i for i in reversed(range(len(items)))
                     if isinstance(items[i], dict) and is_boundary(items[i], chat)), 0)
    changed = None
    for i in range(boundary):
        item = items[i]
        if not isinstance(item, dict):
            continue
        if item.get('role') == 'user' or (chat and item.get('role') == 'tool'):
            key = 'content'
        elif not chat and item.get('type') == 'function_call_output':
            key = 'output'
        else:
            continue
        parts = item.get(key)
        if not isinstance(parts, list):
            continue
        replacement = None
        for j, part in enumerate(parts):
            if isinstance(part, dict) and part.get('type') == 'input_audio':
                if replacement is None:
                    replacement = parts.copy()
                replacement[j] = {'type': 'text' if chat else 'input_text', 'text': '[Earlier audio omitted from this request; re-read if needed.]'}
        if replacement is not None:
            if changed is None:
                changed = items.copy()
            changed[i] = {**item, key: replacement}
    if changed is not None:
        return {'request': {**request, field: changed}, 'source': 'hermes-media-reader'}


class MissingMediaTool(RuntimeError):
    pass


PROFILES = {'music': ('2', '44100', '192k'), 'speech': ('1', '24000', '64k')}


def run_media(path, task_id, mode, start=0, length=0, encoding=None):
    from tools.builtin.files import tool as files
    if not isinstance(path, str) or not path.startswith('/') or '\x00' in path:
        raise ValueError('Absolute path required')
    if files.get_nt_namespace_error(path, verb='Read') or files._is_blocked_device(path):
        raise ValueError('Blocked path')
    ops = files._get_file_ops(task_id or 'default')
    script = Path(__file__).with_name('worker.py').read_bytes()
    code = base64.b64encode(script).decode('ascii')

    def execute(name, action):
        payload = json.dumps([name, action, start, length, encoding]).encode()
        arg = base64.b64encode(payload).decode('ascii')
        cmd = f"python3 -I -c \"import base64;exec(base64.b64decode('{code}'))\" {arg}"
        result = ops._exec(cmd, timeout=55)
        if result.exit_code == 42 and action in ('info', 'clip'):
            tool = 'ffprobe' if action == 'info' else 'ffmpeg'
            raise MissingMediaTool(f'{tool} not found in the task environment. Install FFmpeg there and check PATH.')
        if result.exit_code != 0:
            raise ValueError('Media worker failed')
        return result.stdout.strip()

    resolved = json.loads(execute(path, 'resolve'))
    if not isinstance(resolved, str) or not resolved.startswith('/'):
        raise ValueError('Invalid path')
    if files._is_blocked_device(resolved) or files.get_read_block_error(resolved):
        raise ValueError('Blocked path')
    size, encoded = execute(resolved, mode).split(':', 1)
    data = base64.b64decode(encoded, validate=True)
    if len(data) != int(size):
        raise ValueError('Truncated backend response')
    return data


ERRORS = (ValueError, TypeError, KeyError, OverflowError, OSError, RuntimeError, ImportError, AttributeError, subprocess.SubprocessError)


def probe(path, task_id):
    data = json.loads(run_media(path, task_id, 'info'))
    if not data.get('streams'):
        raise ValueError('No timed audio stream')
    stream = data['streams'][0]
    container = data.get('format', {})
    # Input -ss is relative to the container start, not the first audio sample.
    origin = float(container.get('start_time', 0))
    offset = float(stream.pop('start_time', origin)) - origin
    if 'duration' in stream:
        duration = float(stream['duration'])
    elif container.get('nb_streams') == 1:
        duration = float(container['duration']) - offset
    else:
        raise ValueError('Unknown audio stream duration')
    if not math.isfinite(offset) or not math.isfinite(duration) or duration <= 0:
        raise ValueError('No timed audio stream')
    return dict(stream, duration=duration), offset


def media_info(args, **kwargs):
    try:
        info, _ = probe(args['path'], kwargs.get('task_id'))
        return json.dumps(info)
    except MissingMediaTool as exc:
        return json.dumps({'error': str(exc)})
    except ERRORS:
        return json.dumps({'error': 'Check allowed path, audio stream and ffprobe.'})


def audio_read(args, **kwargs):
    try:
        profile = args.get('profile', 'music')
        if not isinstance(profile, str) or profile not in PROFILES:
            return json.dumps({'error': 'Expected profile: music or speech.'})
        start, length = float(args.get('start', 0)), float(args.get('duration', 300))
        if not math.isfinite(start) or start < 0 or not 0 < length <= 300:
            return json.dumps({'error': 'Require start >= 0 and 0 < duration <= 300 seconds.'})
        path = args['path']
        info, offset = probe(path, kwargs.get('task_id'))
        total = info['duration']
        if start >= total:
            return json.dumps({'error': 'Start is past end of audio.'})
        end = min(total, start + length)
        clip = run_media(path, kwargs.get('task_id'), 'clip', offset + start, end-start, PROFILES[profile])
        if not clip:
            raise ValueError('No samples')
        label = f'Audio {start:.3f}–{end:.3f}s of {total:.3f}s. ' + ('EOF' if end >= total else f'Next start: {end}')
        return {'_multimodal': True, 'content': [
            {'type': 'text', 'text': label},
            {'type': 'input_audio', 'input_audio': {'format': 'mp3', 'data': base64.b64encode(clip).decode('ascii')}}]}
    except MissingMediaTool as exc:
        return json.dumps({'error': str(exc)})
    except ERRORS:
        return json.dumps({'error': 'Cannot read audio. Check allowed path, format and ffmpeg.'})


def register(ctx):
    ctx.register_middleware('llm_request', filter_request)
    for handler, description in [
        (media_info, 'Inspect an audio file and return duration in seconds, codec, sample rate and channel count.'),
        (audio_read, 'Include one audio excerpt as native audio input in the next model request. For long recordings, record notes before calling again; earlier audio is omitted. Times in seconds.')]:
        props = {'path': {'type': 'string', 'description': 'Absolute path in the current task environment'}}
        if handler is audio_read:
            props.update(profile={'type': 'string', 'enum': list(PROFILES), 'default': 'music',
                                  'description': 'Stereo music by default; use speech for compact mono voice recordings.'},
                         start={'type': 'number', 'minimum': 0, 'default': 0},
                         duration={'type': 'number', 'exclusiveMinimum': 0, 'maximum': 300, 'default': 300})
        name = handler.__name__
        ctx.register_tool(name=name, toolset='media_reader', handler=handler,
                          schema={'name': name, 'description': description, 'parameters': {
                              'type': 'object', 'properties': props, 'required': ['path'], 'additionalProperties': False}})