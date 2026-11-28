#!/bin/sh
echo -n 'egress: '
curl -s --max-time 10 https://api.ipify.org || echo '(curl failed)'
echo
echo -n 'ytdlp-detected ip in url: '
u=$(yt-dlp --no-warnings --socket-timeout 15 -f bestaudio/best --no-playlist -g 'https://www.youtube.com/watch?v=JGwWNGJdvx8' 2>/dev/null | tail -1)
echo "$u" | sed -n 's/.*[?&]ip=\([^&]*\).*/\1/p'
echo -n 'hostname: '
hostname
