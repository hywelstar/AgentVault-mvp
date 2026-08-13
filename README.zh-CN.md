# AgentVault

> Never solve the same bug twice. 不要让同一个 Bug 被解决两次。

[English](README.md) | 简体中文

AgentVault 是面向 AI 编程会话的本地优先工程记忆工具。它先以 append-only 的方式保存原始会话字节，再在其上构建可删除、可重建的 SQLite/FTS 索引和工程记忆。

AgentVault 的重点不是“备份聊天记录”，而是保存一个工程问题真实解决时的因果链：

- Problem：遇到了什么问题；
- Evidence：有哪些日志、现象和证据；
- Failed Attempts：哪些方法已经试过但失败；
- Root Cause：最终根因是什么；
- Solution：真正有效的修改是什么；
- Verification：怎样确认问题已经解决；
- Git Why：哪个 commit/diff 落地了修复，以及为什么这样改。

## 从源码一键试跑

需要 Python 3.11+。

Windows PowerShell：

```powershell
.\scripts\quickstart.ps1
```

Linux/macOS/WSL：

```bash
sh scripts/quickstart.sh
```

这个脚本会自动创建 `.venv`、安装本项目、导入脱敏 fixture、运行 `doctor`、列出 session、搜索 `sensor`，并生成 `.tmp/agentvault-context.md`。

## 常用命令

```bash
agentvault doctor
agentvault import-codex ~/.codex/sessions
agentvault sessions
agentvault search "SIM absent"
agentvault case-add -i
agentvault context --query "radio SIM" --output context.md
agentvault mcp
```

Windows 上也可以指定本地路径：

```powershell
agentvault import-codex "C:\Users\你的用户名\.codex\sessions"
```

不过 v0.1 的主要目标平台仍然是 Linux + Codex CLI。真实 Codex session 兼容性最好在 Linux/WSL 下验证。

## 当前状态

AgentVault 目前是 v0.1 开发 MVP，不是生产发布版。核心本地链路已经实现并由脱敏 fixture 覆盖：append-only Codex 导入、可重建 SQLite/FTS、Engineering Case、Failure Memory、Git Why、Context Pack 和本地 stdio MCP。

下一步 release-critical 工作是用真实 Linux Codex CLI session 验证 parser/importer，再补充完整性和发布检查。
