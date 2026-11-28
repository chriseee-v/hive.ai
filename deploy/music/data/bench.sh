#!/bin/sh
run() {
  echo "--- $1"
  start=$(date +%s)
  eval "$2" >/tmp/out.json 2>/tmp/err.txt
  rc=$?
  end=$(date +%s)
  echo "rc=$rc seconds=$((end-start)) bytes=$(wc -c </tmp/out.json)"
  head -c 200 /tmp/err.txt
  echo
}
run 'flat search default' "yt-dlp --no-warnings --socket-timeout 15 --flat-playlist -J 'ytsearch1:shape of you'"
run 'flat search android_vr' "yt-dlp --no-warnings --socket-timeout 15 --extractor-args 'youtube:player_client=android_vr' --flat-playlist -J 'ytsearch1:shape of you'"
run 'full resolve default' "yt-dlp --no-warnings --socket-timeout 15 -f bestaudio/best --no-playlist -J 'ytsearch1:shape of you'"
