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

### EdgeSpeech setup
Requires the Audio cog and the `edge-tts` package.
```
[p]pip install edge-tts
[p]slash enablecog edgespeech
[p]slash sync
```

Then use `/tts` while in a voice channel.

## Source

Full source for both cogs is also available as `vibe-cogs.zip` if you prefer to drop them into your cogs folder manually.
