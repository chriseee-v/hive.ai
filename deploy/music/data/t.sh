#!/bin/sh
VID='https://music.youtube.com/watch?v=vFN3eNe0_Hs'
URL=$(yt-dlp --no-warnings --socket-timeout 15 -f bestaudio/best --no-playlist -g "$VID" 2>/tmp/yt.err | tail -1)
echo "URL_LEN=${#URL}"
head -c 200 /tmp/yt.err
echo
timeout 25 ffmpeg -hide_banner -loglevel warning -nostdin -reconnect 1 -reconnect_streamed 1 -reconnect_on_network_error 1 -reconnect_delay_max 5 -i "$URL" -vn -ac 2 -ar 48000 -f s16le -t 3 pipe:1 >/dev/null 2>/tmp/ff.err
echo "RC=$?"
tail -15 /tmp/ff.err
