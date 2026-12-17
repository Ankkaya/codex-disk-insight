---
name: codex-disk-insight
description: >-
  在 Windows x64 上查看 Codex 项目大小、查找大文件、分析普通、归档和独立聊天引用的文件，或打开恢复区、启动和停止空间透视。
  适用于“看看 Codex 项目占用了多少空间”“哪些 Codex 项目最大”“找找 Codex 聊天里的媒体文件”“清理 Codex 项目文件”等请求。
  若上下文已明确指向 Codex 项目或聊天，也适用于“看看占用多少空间”。范围不明时先确认，不用于整盘或系统清理。
  Use for Codex project disk usage on Windows x64, large files, chat references, cleanup review and recovery.
  Examples include “How much disk space do my Codex projects use?” and “Find large files referenced in archived Codex chats.”
---

以本文件所在目录为基准定位 scripts/start.cmd。仅用于 Windows x64。不要依赖用户当前目录、全局 Python 或固定端口。

- 打开或扫描时，在 PowerShell 中使用调用运算符运行绝对路径，例如 & "<技能目录>\scripts\start.cmd" start。脚本会自动打开默认浏览器，输出本机 URL。若由客户端打开预览，改用 start --no-browser，然后打开输出中的 URL。首次启动会在当前用户的 LocalAppData 解压校验过的运行环境。内置运行包缺失或校验失败时，请提示用户重新安装技能。
- 查询状态用 status。停止用 stop，若有任务进行中，等完成后重试。禁止按进程名批量终止 Python。
- 仅在本机使用生成的回环地址。若显示只读模式，说明缺少或不兼容的索引，不要修改 Codex 数据库、猜测项目归属或切换到其他用户的资料。
- 默认只扫描。聊天文件按路径引用关联，同一文件可能被多次引用。不要将引用解释为创建证明。
- 对删除、恢复、结束进程等请求，打开对应界面让用户自行选择并执行。不得用接口绕开确认，不要发送聊天、文件路径、快照或恢复数据到外部。
