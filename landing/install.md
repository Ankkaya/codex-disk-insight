# Codex Disk Insight for Windows 10/11 x64

1. Download [the offline package](./codex-disk-insight-0.0.1-windows-x64-offline.zip) relative to this document into a temporary directory.
2. Verify the archive SHA-256 is 7e7cc6fcd5c23bac98bfe1894dc9a490ff92a8a9e15bd8d777c9639b67d483a2. Stop on mismatch.
3. Extract the archive, inspect install.cmd and run it as the current user with a newline on stdin for pause. Do not overwrite an existing installation.
4. After success, run skills/codex-disk-insight/scripts/start.cmd start under CODEX_HOME (default %USERPROFILE%/.codex). Open the returned dashboard URL if it did not open automatically. Restart Codex to load the skill.
