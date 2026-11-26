# ollama-watch

Claude ka `watch` skill, but for local Ollama. Ollama me "skills" ka concept nahi hota, isliye yeh ek standalone CLI hai.

## Setup
```
ollama pull llama3.2-vision        # ya qwen2.5vl / gemma3 / llava
pip install yt-dlp                 # URL ke liye
pip install faster-whisper         # optional: captions na ho to
# ffmpeg bhi install hona chahiye
```

## Use
```
python ollama_watch.py "https://youtu.be/XXXX" -q "Is video me kya sikhaya gaya?"
python ollama_watch.py clip.mp4 --frames 12 --vision-model qwen2.5vl --text-model llama3.1
python ollama_watch.py clip.mp4 --start 1:30 --end 3:00
```

## Kaise kaam karta hai
1. yt-dlp se download + captions (ya faster-whisper)
2. ffmpeg se N frames, uniformly
3. Har frame ko vision model describe karta hai (chhote models ek saath bohot images pe kamzor hote hain)
4. Frame notes + transcript se final answer

Option: `--host` (remote Ollama), `--width`, `--no-transcript`, `--keep`.
