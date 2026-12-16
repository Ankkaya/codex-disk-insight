# Codex 空间透视 1.0.0

适用于 Windows 10/11 x64，需有本地 Codex 数据。请先完整解压。无需管理员权限、系统 Python 或 Node.js。

## 安装和启动

双击 install.cmd，将技能复制到当前 CODEX_HOME 的 skills 目录。未设置 CODEX_HOME 时使用用户主目录下的 .codex。安装不会覆盖同名技能。重启 Codex 后输入以下内容。

    $codex-disk-insight 打开项目空间分析页面

也可直接双击 open.cmd 使用，不会安装技能。服务只监听 127.0.0.1，端口自动分配。重复启动会复用同一个服务。若浏览器未自动打开，请使用启动输出中的地址。

在解压目录下用 PowerShell 管理服务。

    .\skills\codex-disk-insight\scripts\start.cmd start --no-browser
    .\skills\codex-disk-insight\scripts\start.cmd status
    .\skills\codex-disk-insight\scripts\start.cmd stop

关闭网页后默认空闲 15 分钟退出。任务运行时禁止停止。页面休眠、系统睡眠等可能中断心跳，若已退出请重新启动。新版本安装前先停止旧服务，将原技能文件夹备份到 skills 目录外。

## 使用边界

- 离线包内含 CPython 和 psutil，精简包首次启动需联网下载并校验 SHA-256。使用 Windows 自带的 tar、certutil、findstr，精简包另需 curl。受组织策略限制时请联系管理员。
- 默认扫描本机配置的项目目录、聊天索引和本地消息里的路径。聊天引用只说明文件被提及，独立聊天和归档聊天也可能引用同一文件。容量为逻辑大小，不等同实际可释放空间。
- 使用本机私有数据格式，支持数字版本后缀的 state 和 thread_history SQLite 索引及会话日志回退。缺少必要配置或索引会显示只读提示，统计可能不完整。没有项目时请先确认 Codex Desktop 已建立项目和聊天。
- 本机网页会显示项目名、路径和聊天标题。应用不上传扫描结果。使用可信的 Windows 账户，勿转发端口或共享服务数据。网页支持移入恢复区、直接恢复和结束特定进程，处理前先保存工作。移入恢复区不会释放空间，也不会删除 Codex 的项目或聊天元数据。恢复不会覆盖同名文件。
- 运行环境、快照、服务状态及恢复清单位于 %LOCALAPPDATA%\CodexDiskInsight。跨盘移入的内容可能留在原盘的隐藏命名路径。发布版不导入其他版本的恢复清单。请用原版本恢复旧记录，避免同时用多个版本管理同一目录。卸载前先恢复所需内容，勿直接删除数据目录。
- 默认浏览器由 Windows 文件关联决定。出现故障可在上面的目录按配置子目录查看 startup.log，分享日志前请移除个人信息。
