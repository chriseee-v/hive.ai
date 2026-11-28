#!/bin/sh
VID='https://www.youtube.com/watch?v=JGwWNGJdvx8'
for client in web_safari web_embedded tv mweb android ios; do
  u=$(yt-dlp --no-warnings --socket-timeout 15 --extractor-args "youtube:player_client=$client" -f bestaudio/best --no-playlist -g "$VID" 2>/tmp/e.txt | tail -1)
  if [ -z "$u" ]; then echo "$client: NO URL $(head -c 100 /tmp/e.txt)"; continue; fi
  timeout 12 ffmpeg -hide_banner -loglevel error -nostdin -i "$u" -vn -ac 2 -ar 48000 -f s16le -t 2 pipe:1 >/dev/null 2>/tmp/f.txt
  echo "$client: RC=$? $(head -c 80 /tmp/f.txt)"
done
