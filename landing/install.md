# Codex Disk Insight for Windows 10/11 x64

1. Download [the offline package](./codex-disk-insight-1.0.0-windows-x64-offline.zip) relative to this document into a temporary directory.
2. Verify the archive SHA-256 is 8ae27d4213f212b52e64ccd8bb705edb146ac2c21c09540c3419a258ef455cbe. Stop on mismatch.
3. Extract the archive, inspect install.cmd and run it as the current user with a newline on stdin for pause. Do not overwrite an existing installation.
4. After success, run skills/codex-disk-insight/scripts/start.cmd start under CODEX_HOME (default %USERPROFILE%/.codex). Open the returned dashboard URL if it did not open automatically. Restart Codex to load the skill.
