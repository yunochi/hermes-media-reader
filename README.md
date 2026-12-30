# hermes-media-reader 0.1.0

Linux, Hermes v1.1.2, ffmpeg (libmp3lame) and ffprobe. Run `python -B test_reader.py -v` in the Hermes environment. From this directory run `sh install.sh` (copy only, refuses overwrite), `hermes plugins enable hermes-media-reader`, then restart the affected Hermes clients. Disable with `hermes plugins disable hermes-media-reader` and restart.

Run `sh install.sh --update` to overwrite `__init__.py`, `worker.py`, `plugin.yaml` and `README.md` without a backup, then restart the affected clients. Other files and plugin enablement are left alone.

## FFmpeg dependencies

Install FFmpeg in the **task environment** (inside the container or remote machine if applicable). `media_info` needs `ffprobe`; `audio_read` needs both `ffprobe` and `ffmpeg` with the `libmp3lame` encoder. The request filter needs neither executable. Nothing is installed automatically.

- Arch Linux: `sudo pacman -S ffmpeg`
- Debian/Ubuntu: `sudo apt update && sudo apt install ffmpeg`

Check `ffprobe -version` and `ffmpeg -encoders` in that environment. Ensure both executables are on PATH and `libmp3lame` is listed.

## Privacy and permissions

Use only with permission. The selected audio is sent to the configured model, which may be hosted by an external provider. Only enable this plugin in trusted conversations and use recordings you have permission to share with that provider.

## File access and usage

Tools run Python 3, ffmpeg and ffprobe in the Linux task environment via Hermes file operations, using its device and internal read guards. No host fallback. The plugin adds no directory allowlist; configure access in the task environment. Requires the v1.1.2 internal file API and a backend capable of returning a full Base64 clip. Offline tests substitute the shell transport. Audio goes to the configured model. No automatic scanning. `media_info(path)` returns duration seconds and audio parameters. `audio_read(path, start=0, duration=300, profile="music")` re-encodes the first audio stream as CBR MP3. `music` (default) uses 44.1 kHz stereo at 192 kbps; `speech` uses 24 kHz mono at 64 kbps. A five-minute segment requires approximately 9.6 MB or 3.2 MB respectively after Base64 encoding. Use an absolute path. Ask the agent to note each segment and follow Next start until EOF. Not for fidelity comparisons. No video frame processing.

When enabled, llm_request uses api_mode, not provider names. Responses (codex_responses or responses) uses input and replaces old user and function output audio with input_text. Chat Completions (chat_completions) uses messages and replaces old user and tool audio with text; assistant tool_calls with an ID and function name also count as boundaries. Missing or unknown modes pass through. It replaces only input_audio before the last nonempty non-commentary assistant message or named function call with call_id (status absent/completed). It preserves disk files and history. Reattachments and retries with unchanged input are retained. This is a heuristic, not delivery confirmation: synthetic responses, removed statuses, compaction or reordered history can affect results. It does not prevent upstream preparation, logs or transport retries. Native tool audio still requires a compatible adapter and backend; filtering does not add audio support.