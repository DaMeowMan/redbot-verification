# vibe-cogs

Personal Redbot cogs.

## Cogs in this repo

### Gatekeeper
Join approval system. New members are held until the approver (server owner by default) answers yes or no in a DM (supports buttons + natural language replies). Soft, cute embeds.

### EdgeSpeech
Text-to-speech in voice channels using Microsoft Edge voices. Integrates with Red's Audio cog — pauses the current track, speaks, then resumes.

## Install

```
[p]repo add vibecogs https://github.com/DaMeowMan/redbot-verification
[p]cog install vibecogs gatekeeper
[p]cog install vibecogs edgespeech
[p]load gatekeeper
[p]load edgespeech
```

### Gatekeeper setup
```
[p]gate memberrole @Member
[p]gate enable
[p]gate preview
```

### EdgeSpeech setup (this one is finicky)

EdgeSpeech needs `edge-tts`. Downloader often fails to install the requirement even when the package is available, so do it manually first.

**Docker (recommended):**
```
docker exec -it <container_name> pip install edge-tts
```

**Then either:**

1. Try the normal install again:
```
[p]cog install vibecogs edgespeech
[p]load edgespeech
```

2. Or if Downloader keeps failing, just drop the folder into your actual cog path (check with `[p]paths`) and load it:
```
docker cp /path/to/edgespeech <container_name>:/mycogs/edgespeech
[p]load edgespeech
```

After it's loaded:
```
[p]slash enablecog edgespeech
[p]slash sync
```

Then use `/tts` while in a voice channel.

**Notes:**
- Requires the Audio cog.
- Check your real cog path with `[p]paths` — it is often `/mycogs`, not `/data/cogs`.
- If Downloader says the requirement failed after you already installed `edge-tts`, just load the cog manually. The package is already there.

## Source

Full source for both cogs is also available as `vibe-cogs.zip` if you prefer to drop them into your cogs folder manually.
