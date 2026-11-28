#!/bin/sh
rm -rf /data/music/ytdlp/*
u=$(yt-dlp --no-warnings --socket-timeout 15 -f bestaudio/best --no-playlist -g 'https://www.youtube.com/watch?v=JGwWNGJdvx8' 2>/dev/null | tail -1)
echo "URLLEN=${#u}"
echo "$u" | head -c 180
echo
timeout 20 ffmpeg -hide_banner -loglevel error -nostdin -i "$u" -vn -ac 2 -ar 48000 -f s16le -t 3 pipe:1 >/dev/null 2>/tmp/f.err
echo "RC=$?"
tail -3 /tmp/f.err
