# Alexa+ add-on content

A complete, ready-to-deploy manifest already exists at [addon-package/addon.json](addon-package/addon.json), built from Amazon's documented schema. Use that directly. The values below are kept as a reference for editing or regenerating it.

`alexa-ai new mcp` generates the manifest structure. If you use the generated file instead, fill these values in.

## Identity
- `manifestVersion`: `1.0`
- `name.value`: `Hivedeck Control` (≤30 chars)
- `name.spokenForm`: optional — `"Hivedeck": "ˈhaɪvdɛk"` if you want a pronunciation hint
- `storeListing.distributionCountries`: `["US"]` (add your country codes)

## Descriptions
`shortDescription` (≤123):
```
Control and monitor your paired machines, music, lights, PS5, tasks and automations from Alexa+.
```

`fullDescription` (≤4000):
```
Hivedeck connects Alexa+ to your personal command centre. Ask what is playing, skip a track, set the volume, turn lights on or off, check the status of your Windows machine, start or stop a PS5 session, list tasks, check services, and trigger n8n workflows. Commands are relayed through your own Hivedeck hub to the paired machine that owns the capability. Results are returned as natural voice responses. Sensitive actions can be confirmed before they run.
```

`examplePhrases` (3–4, each ≤200):
```
Alexa, ask Hivedeck what's playing.
Alexa, tell Hivedeck to play Waka Waka.
Alexa, ask Hivedeck to turn the lights off.
Alexa, ask Hivedeck for the status of my machines.
```

## Compliance URLs (public, no sign-in required)
- `privacyPolicyUrl`: `https://deck.hivedeck.online/privacy`
- `termsOfUseUrl`: `https://deck.hivedeck.online/terms`

## Media assets (public PNGs, no sign-in required)
- `mediaAssets.icons.light`: all six sizes:
  - `https://deck.hivedeck.online/alexa-assets/icon-72.png` (72×72)
  - `https://deck.hivedeck.online/alexa-assets/icon-64.png` (64×64)
  - `https://deck.hivedeck.online/alexa-assets/icon-88.png` (88×88)
  - `https://deck.hivedeck.online/alexa-assets/icon-126.png` (126×126)
  - `https://deck.hivedeck.online/alexa-assets/icon-180.png` (180×180)
  - `https://deck.hivedeck.online/alexa-assets/icon-241.png` (241×241)
- `mediaAssets.carouselImages`: `https://deck.hivedeck.online/alexa-assets/carousel.png` (600×900)
  - `altText`: `The Hivedeck command centre: an orange hive mark on a dark background.`
- `mediaAssets.bannerImages` (optional): `https://deck.hivedeck.online/alexa-assets/banner.png` (1200×600)

> These are branded placeholder assets generated for development testing. Replace them before certification if you want custom artwork.

## Integration
- `integrations[].type`: `MCP`
- `integrations[].config.endpoints.default.type`: `HTTPS`
- `integrations[].config.endpoints.default.uri`: `https://deck.hivedeck.online/mcp`
- Answer "Yes" when asked whether the add-on requires account linking.

## Account linking
Run after `alexa-ai new`:
```bash
alexa-ai configure-account-linking \
  --addon-id <add-on-id> \
  --stage development \
  --client-id alexa-hivedeck-addon
```
When prompted for the client secret, use the value from:
```bash
ssh <ec2> "xxd -p -c 256 /home/ubuntu/hivedeck-mcp-client-secret"
```
Alexa discovers endpoints automatically from `https://deck.hivedeck.online/.well-known/oauth-authorization-server`.
Register every redirect URI that `alexa-ai configure-account-linking` prints in `HIVEDECK_MCP_REDIRECTS` on EC2 if it reports anything outside `alexa.amazon.<tld>/api/skill/link/...`, then restart `hivedeck-alexa-mcp.service`.
