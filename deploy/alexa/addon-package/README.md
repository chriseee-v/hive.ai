# Ready-to-deploy Alexa+ add-on package

`addon.json` in this directory is filled in from Amazon's documented schema and is ready for `alexa-ai deploy`.

## Use it

After installing the Alexa AI CLI and running `alexa-ai configure`:

```bash
# Option A: use this directory directly
cp -r deploy/alexa/addon-package /path/to/your-project/
cd /path/to/your-project/addon-package
alexa-ai deploy

# Option B: scaffold first, then replace the generated manifest
alexa-ai new mcp --name "Hivedeck Control" --locale en-US \
  --mcp-server-url "https://deck.hivedeck.online/mcp"
cp deploy/alexa/addon-package/addon.json <your-project>/addon-package/addon.json
cd <your-project>
alexa-ai deploy
```

Then configure account linking (the manifest already has `accountLinking.enabled: true`):

```bash
alexa-ai configure-account-linking \
  --addon-id <add-on-id> --stage development \
  --client-id alexa-hivedeck-addon
```

Masked client secret prompt:

```
b4e61c16a0ac5c0b75c74156bab33c95a6ba85a64df3c206ac545b819e553db1
```

## What is already filled in
- MCP endpoint: `https://deck.hivedeck.online/mcp`
- Public privacy/terms URLs and all six icon sizes + carousel + banner
- Four example phrases and full/short descriptions
- `accountLinking.enabled: true`

Alexa discovers the OAuth endpoints from `https://deck.hivedeck.online/.well-known/oauth-authorization-server`; no manual URL entry is needed.

If the CLI reports redirect URIs outside `https://alexa.amazon.<tld>/api/skill/link/...`, send them over — the EC2 side needs them added to `HIVEDECK_MCP_REDIRECTS`.
