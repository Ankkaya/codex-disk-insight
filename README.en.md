# Codex Disk Insight 0.0.2

[简体中文](README.md)

Explore disk usage by Codex project, locate large files in a treemap, and trace file references in active, archived and standalone chats.

Requires Windows 10/11 x64 and local Codex data. Python and psutil are bundled.

## Install and launch

Send this line in a Codex chat.

```text
$skill-installer install https://github.com/Ankkaya/codex-disk-insight/tree/main/skills/codex-disk-insight
```

Restart Codex after installation and ask the following question.

> How much disk space do my Codex projects use?

If the dashboard does not open, invoke the skill directly.

    $codex-disk-insight Open the project storage dashboard

On first launch, Windows certutil, findstr and tar verify and extract the bundled runtime. The service listens only on localhost and opens the dashboard in your browser. If the browser does not open, use the URL returned by the skill. Repeated launches reuse the service. It shuts down after 15 idle minutes by default.

## Data and recovery

- Scans read configured project directories and file paths mentioned in local chats. A reference does not prove who created a file. Logical sizes may differ from reclaimable space.
- Missing or incompatible local indexes can cause incomplete results and read-only mode. Scan results stay local. The dashboard displays private paths and chat titles. Do not forward its port.
- Save your work before ending processes or moving files. Recovery still uses disk space and leaves Codex project and chat metadata intact. Restores never overwrite existing files.
- Runtime data and recovery manifests live under `%LOCALAPPDATA%\CodexDiskInsight`. Cross-volume recovery data may stay on the original drive. Version 0.0.2 reads compatible 0.0.1 recovery manifests for the same profile. Invalid records block new moves. Restore needed files before uninstalling. Keep recovery data intact.
- Before upgrading, stop the idle service and back up the existing skill outside the skills directory.

[Third-party notices](skills/codex-disk-insight/THIRD_PARTY.md)

## Move items from Recovery to the Recycle Bin

- To restore an entire record to its original location, choose **Restore** in the Recovery list.
- To move individual files, open **View**, select files and choose **Move to Recycle Bin**. **Select all on this page** selects only the individual files listed on the current page.
- To move an entire record, choose **Move to Recycle Bin** on its row. Review the folders, all their contents and any external files before confirming.

Files in the Windows Recycle Bin still use disk space. If Windows cannot recycle an item, the app leaves it in Recovery and never falls back to permanent deletion.

To get files or folders back, drag them from the Recycle Bin to your preferred location. If you choose **Restore** in Windows, the items return to a staging folder. Windows may ask you to recreate that folder. Restored items will not automatically reappear in the Recovery list. The results show each original path and Windows restore location.

## Upgrades and scanning

For upgrades, back up recovery data and replace the entire skill after stopping the old service. Keep CODEX_HOME and cross-drive recovery paths unchanged. If you move part of a record to the Recycle Bin, use the updated application to read the remaining record.

A priority scan also refreshes other projects' references. The scanner combines history with session logs. Outside project roots only supported media and editing formats in selected personal folders and generated_images count toward usage. Unreadable messages may leave gaps.
