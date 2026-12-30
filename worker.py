import base64, json, os, stat, subprocess, sys
from pathlib import Path

path, mode, start, length, encoding = json.loads(base64.b64decode(sys.argv[1]))
source = Path(path).resolve(strict=True)
if not source.is_file():
    sys.exit(2)
if mode == 'resolve':
    print(json.dumps(str(source)))
    sys.exit(0)
fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
target = Path(f'/proc/self/fd/{fd}')
if not stat.S_ISREG(os.fstat(fd).st_mode) or str(target.resolve(strict=True)) != path:
    sys.exit(2)
common = ['-v','error','-protocol_whitelist','file','-format_whitelist','mov,mp3,ogg,wav,flac,aac,matroska']
if mode == 'info':
    cmd = ['ffprobe', *common, '-select_streams','a:0','-show_entries',
           'stream=codec_name,channels,sample_rate,start_time,duration:format=nb_streams,start_time,duration','-of','json','-i',str(target)]
else:
    channels, rate, bitrate = encoding
    # FFmpeg time options reject scientific notation for small offsets.
    cmd = ['ffmpeg', *common, '-ss',f'{start:.6f}','-i',str(target),'-t',f'{length:.6f}',
           '-map','0:a:0','-map_metadata','-1','-ac',channels,'-ar',rate,'-c:a','libmp3lame',
           '-b:a',bitrate,'-abort_on','empty_output','-f','mp3','pipe:1']
try:
    data = subprocess.check_output(cmd,pass_fds=(fd,),stdin=subprocess.DEVNULL,timeout=45)
except FileNotFoundError:
    sys.exit(42)  # executable missing in the task environment
print(str(len(data)) + ':' + base64.b64encode(data).decode('ascii'))