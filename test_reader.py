import copy, unittest, runpy
from pathlib import Path
from agent.codex_responses_adapter import _chat_messages_to_responses_input, _preflight_codex_input_items

plugin = Path(__file__).with_name('__init__.py')
audio = dict(type='input_audio', input_audio=dict(data='AAAA', format='wav'))
u = dict(role='user', content=[dict(type='text', text='test'), audio])
s = dict(role='assistant', content='OK')
q = dict(role='user', content='므아')
def call(*ids):
    return dict(role='assistant', content=None, tool_calls=[dict(id=i,type='function',function=dict(name='audio_read',arguments='{}')) for i in ids])
def out(i):
    return dict(role='tool', tool_call_id=i, content=[audio])

def wire(ms):
    return _preflight_codex_input_items(_chat_messages_to_responses_input(ms, current_issuer_kind='codex_backend'))

class Test(unittest.TestCase):
    def test_responses_mode(self):
        f = runpy.run_path(str(plugin))['filter_request']
        req = dict(input=wire([u,s,u]))
        self.assertIsNone(f(req))
        self.assertIsNone(f(req, provider='openai-codex', api_mode='unknown'))
        result = f(req, provider='custom', api_mode='codex_responses')
        self.assertTrue(result)
        self.assertEqual(result['request']['input'][0]['content'][-1]['type'], 'input_text')
        self.assertEqual(result['request']['input'][-1], req['input'][-1])

    def test_chat(self):
        f = runpy.run_path(str(plugin))['filter_request']
        req = dict(messages=[u,call('a'),out('a'),call('b','c'),out('b'),out('c')],model='test')
        original = copy.deepcopy(req)
        for mode in ('anthropic_messages','codex_responses',None):
            self.assertIsNone(f(req,api_mode=mode))
        result = f(req,api_mode='chat_completions',provider='custom')
        self.assertTrue(result)
        ms = result['request']['messages']
        for i in (0,2):
            self.assertEqual(ms[i]['content'][-1]['type'],'text')
        self.assertEqual(ms[2]['tool_call_id'],'a')
        self.assertEqual(ms[3:],original['messages'][3:])
        self.assertEqual(req,original)
        self.assertIsNone(f(result['request'],api_mode='chat_completions'))
        self.assertIsNone(f(dict(messages=[u,dict(call('a'),status='failed')]),api_mode='chat_completions'))

    def test_boundary(self):
        for ms,n in [([u,s,q],0),([u],1),([u,s,u],1),([q,call('a'),out('a'),call('b'),out('b')],1),([q,call('a','b'),out('a'),out('b')],2),([u,s,u,u],2)]:
            req = dict(input=wire(ms),model='test')
            original = copy.deepcopy(req)
            f = runpy.run_path(str(plugin))['filter_request'] if plugin.exists() else lambda **kw: None
            for _ in range(2):
                r = (f(request=req, provider='openai-codex',api_mode='codex_responses') or {}).get('request',req)
                self.assertEqual(str(r).count('input_audio'),n)
                self.assertEqual(req, original)
                self.assertEqual(r['model'],'test')
    def test_incomplete(self):
        f = runpy.run_path(str(plugin))['filter_request']
        for status in ['incomplete','failed','cancelled']:
            req = dict(input=[u,dict(s,status=status),q])
            self.assertFalse(f(request=req,provider='openai-codex',api_mode='codex_responses'))

    def test_missing_tools(self):
        import json, os, shutil, subprocess, tempfile, wave
        from types import SimpleNamespace
        from unittest.mock import patch
        from tools.builtin.files import tool as files
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'test.wav')
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', ''))
                stream.writeframes(bytes(16000))
            Path(d,'python3').symlink_to(shutil.which('python3'))
            def run(command, timeout):
                proc = subprocess.run(['/bin/sh','-c',command], env=dict(os.environ, PATH=d),
                                      capture_output=True, text=True, timeout=timeout)
                return SimpleNamespace(exit_code=proc.returncode, stdout=proc.stdout)
            mod = runpy.run_path(str(plugin))
            args = dict(path=str(path))
            with patch.object(files, '_get_file_ops', return_value=SimpleNamespace(_exec=run)):
                for name in ('media_info','audio_read'):
                    with self.subTest(tool=name):
                        self.assertIn('ffprobe not found', json.loads(mod[name](args))['error'])
                Path(d,'ffprobe').symlink_to(shutil.which('ffprobe'))
                self.assertEqual(json.loads(mod['media_info'](args))['duration'], 1)
                self.assertIn('ffmpeg not found', json.loads(mod['audio_read'](args))['error'])

    def test_reader(self):
        import tempfile, subprocess, json, yaml, base64
        from unittest.mock import patch
        from hermes_cli import plugins as p
        from hermes_cli.middleware import apply_llm_request_middleware
        from session_rules.turns import _is_multimodal_tool_result
        m = p.PluginManager()
        manifest = p.PluginManifest(**yaml.safe_load(plugin.with_name('plugin.yaml').read_text()))
        ctx = p.PluginContext(manifest,m)
        mod = runpy.run_path(str(plugin))
        mod['register'](ctx)
        from tools.builtin.files import tool as files
        from types import SimpleNamespace
        def run(command,timeout):
            r = subprocess.run(['sh','-c',command],capture_output=True,text=True,timeout=timeout)
            return SimpleNamespace(exit_code=r.returncode,stdout=r.stdout)
        with tempfile.TemporaryDirectory() as d, patch.object(files,'_get_file_ops',return_value=SimpleNamespace(_exec=run)) as get_ops:
            path = str(Path(d)/'샘플 음성.m4a')
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=2',path],check=True)
            args = dict(path=path)
            meta=json.loads(mod['media_info'](args, task_id='case1'))
            get_ops.assert_called_with('case1')
            self.assertAlmostEqual(meta['duration'],2,delta=.1)
            with patch.object(files,'get_read_block_error',return_value='blocked'):
                self.assertIn('error',json.loads(mod['media_info'](args)))
            with patch.object(files,'_get_file_ops',side_effect=ValueError('missing backend')):
                self.assertIn('error',json.loads(mod['audio_read'](args)))
            link = Path(d, 'link.m4a')
            link.symlink_to(path)
            self.assertEqual(json.loads(mod['media_info'](dict(path=str(link)))), meta)
            with patch.object(files, 'get_read_block_error', return_value='blocked') as guard:
                self.assertIn('error', json.loads(mod['media_info'](dict(path=str(link)))))
                guard.assert_called_once_with(str(Path(path).resolve()))
            for denied in ('relative.wav', '/dev/zero', d):
                self.assertIn('error', json.loads(mod['media_info'](dict(path=denied))))
            r = mod['audio_read'](dict(args,start=1,duration=1))
            self.assertTrue(_is_multimodal_tool_result(r),str(r)[:100])
            raw = base64.b64decode(r['content'][1]['input_audio']['data'])
            pcm = subprocess.check_output(['ffmpeg','-v','error','-i','pipe:0','-f','s16le','-ac','1','-ar','16000','pipe:1'],input=raw)
            self.assertAlmostEqual(len(pcm)/32000,1,delta=.15)
            for options, expected in [({}, ('44100', 2, '192000')),
                                      ({'profile':'music'}, ('44100', 2, '192000')),
                                      ({'profile':'speech'}, ('24000', 1, '64000'))]:
                result = mod['audio_read']({**args, **options}) if options else r
                clip = base64.b64decode(result['content'][1]['input_audio']['data'])
                probe = subprocess.check_output(['ffprobe','-v','error','-show_entries',
                    'stream=codec_name,sample_rate,channels,bit_rate','-of','json','pipe:0'],input=clip)
                stream = json.loads(probe)['streams'][0]
                self.assertEqual(stream['codec_name'], 'mp3')
                self.assertEqual((stream['sample_rate'],stream['channels'],stream['bit_rate']), expected)
            self.assertIn('profile', json.loads(mod['audio_read'](dict(args,profile='other')))['error'])
            req = dict(input=wire([u,call('a'),dict(out('a'),content=r['content'])]))
            with patch.object(p,'_delivery_manager',return_value=m):
                result=apply_llm_request_middleware(req,provider='openai-codex',api_mode='codex_responses')
                self.assertTrue(result.changed)
                self.assertEqual(str(result.payload).count('input_audio'),1)
                self.assertIn('audio_url',result.payload['input'][-1]['output'][-1])
                self.assertEqual(str(req).count('input_audio'),2)
            # Cover art can put the container start 1 us before the audio.
            with patch.dict(mod['audio_read'].__globals__, probe=lambda *_: (dict(duration=2), 0.025057 - 0.025056)):
                tiny_offset = mod['audio_read'](dict(args, start=0, duration=1))
            self.assertTrue(_is_multimodal_tool_result(tiny_offset), str(tiny_offset)[:100])
            video = str(Path(d, 'delayed.mov'))
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=s=32x32:d=5',
                            '-itsoffset','2','-f','lavfi','-i','sine=duration=2',
                            '-c:v','mpeg4','-c:a','pcm_s16le',video],check=True)
            last = mod['audio_read'](dict(path=video,start=1,duration=2))
            self.assertEqual(last['content'][0]['text'], 'Audio 1.000–2.000s of 2.000s. EOF')
            self.assertEqual(json.loads(mod['media_info'](dict(path=video)))['duration'], 2)
            first = mod['audio_read'](dict(path=video,duration=1))
            self.assertIn('Next start: 1', first['content'][0]['text'])
            self.assertIn('past end', json.loads(mod['audio_read'](dict(path=video,start=2)))['error'])
            mkv = str(Path(d, 'short-audio.mkv'))
            mka = str(Path(d, 'audio-only.mka'))
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=s=32x32:d=5',
                            '-f','lavfi','-i','sine=duration=2','-c:v','mpeg4','-c:a','pcm_s16le',mkv,
                            '-map','1:a','-c:a','pcm_s16le',mka],check=True)
            last = mod['audio_read'](dict(path=mka,duration=2))
            self.assertEqual(last['content'][0]['text'], 'Audio 0.000–2.000s of 2.000s. EOF')
            result = mod['audio_read'](dict(path=mkv,duration=2))
            self.assertTrue(isinstance(result, str), str(result)[:100])
            self.assertIn('error', json.loads(result))
            self.assertIn('error', json.loads(mod['media_info'](dict(path=mkv))))
            for bad in [dict(start=-1),dict(duration=301),dict(start=5),dict(path='/etc/passwd')]:
                self.assertIn('error',json.loads(mod['audio_read']({**args,**bad})))

if __name__ == '__main__': unittest.main()