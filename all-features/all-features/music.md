# Music — step-by-step

Backend: `GET/POST /api/music`. The Music tab and these tools control the same player.

## What is playing?
1. Call `now_playing`.
2. Read `title`, `status`, `current.pos`, `speakers`.
3. If `available` is false, report `error` — do not fall back to SMTC or local media.

## Play a song by name
1. Call `music_search` with `{"query": "<song name>"}`.
2. Pick the best result. Call `music_control` with
   `{"op":"add","url":"<result.url>","now":true}` to play immediately, or
   `{"now":false}` to append to the queue.
3. Wait a moment, call `now_playing` to confirm the title changed.

## Transport
`music_control` ops: `play`, `pause`, `next`, `prev`, `stop`, `seek` (`pos` seconds),
`jump` (`id`), `remove` (`id`), `move` (`id`,`to`), `clear`, `master` (`value` 0-100),
`level` (`id`,`value`), `on` (`id`,`value` bool).

## Output device
1. `music_devices` lists PCM devices and the selected one.
2. `music_set_device` with `{"device":"<id>"}` switches the PC's audio output and
   restarts the snapclient. The choice is remembered by the watchdog.

## Troubleshooting
- 403 / stream errors: the player recovers automatically with a fresh link.
- `speakers: []`: the Windows snapclient is down; the scheduled watchdog
  "ChillAI Music Client Watchdog" restarts it within a minute.
- Sound comes from the snapclient's output device (Echo Pop by default), not from
  the browser tab. The iPad needs "Open the browser player" to hear audio.
