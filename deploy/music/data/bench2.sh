#!/bin/sh
run() {
  echo "--- $1"
  start=$(date +%s)
  eval "$2" >/tmp/out.json 2>/tmp/err.txt
  rc=$?
  end=$(date +%s)
  echo "rc=$rc seconds=$((end-start)) bytes=$(wc -c </tmp/out.json)"
  head -c 160 /tmp/err.txt
  echo
}
URL=$(yt-dlp --no-warnings --extractor-args 'youtube:player_client=android_vr' --flat-playlist -J 'ytsearch1:shape of you' 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print((d.get('entries') or [{}])[0].get('url',''))")
echo "url=$URL"
run 'full resolve cached repeat' "yt-dlp --no-warnings --socket-timeout 15 -f bestaudio/best --no-playlist -J 'ytsearch1:shape of you'"
run 'android_vr full resolve' "yt-dlp --no-warnings --socket-timeout 15 --extractor-args 'youtube:player_client=android_vr' -f bestaudio/best --no-playlist -J 'ytsearch1:shape of you'"
run 'get url only' "yt-dlp --no-warnings --socket-timeout 15 --extractor-args 'youtube:player_client=android_vr' -f bestaudio/best --no-playlist -g '$URL'"
