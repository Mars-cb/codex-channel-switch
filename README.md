# Codex Channel Switch

Linux 桌面端的非官方渠道选择扩展，附带独立的 MCP 渠道管理面板。

同一窗口可以按聊天选择本机已登录的 codex、codex2、codex3 等账号或中转。左下角额度面板可并排核对多个账号的剩余额度与重置时间。账号目录规则和历史列表范围见[桌面说明](desktop/README.md)。

## 新聊天弹窗

适配 UOS 20 x86_64 上的 ChatGPT 26.1218.51550 用户级安装。启动器要求 Python 3.11 在 PATH 中，客户端位于 `~/.local/opt/chatgpt/usr/lib/chatgpt`，已有渠道配置位于 `~/.codex/config.toml`。请先备份自己的启动入口。

在仓库根目录执行以下命令。首次构建需要约 800 MB 额外空间。

```sh
dest="$HOME/.codex/desktop-extensions/channel-switch"
mkdir -p "$dest"
cp desktop/{launch,build.py,picker.js,codex_proxy.py,manage.py} "$dest/"
chmod +x "$dest/launch"
python3.11 "$dest/build.py"
```

使用 Bash 执行上述命令。将用户级 chatgpt.desktop 的 Exec 设置为该 launch 的绝对路径并保留 %U 参数。完全退出后从桌面图标启动，点击「新聊天」选择渠道。只在本地 Codex 模式使用，发送前确认输入框显示的模型。选择中转服务意味着该服务将接收本次会话内容。

扩展会为每个渠道保存默认模型，并在新建会话请求中同时指定服务商和模型。桌面服务以账户模式启动，保留原生模型列表和工作区信息。渠道选择只用于本次本地新聊天。配置保存在 `~/.codex/channel-switch.json`，不包含密钥。扩展根据客户端内部代码生成本地运行副本，不改原包。升级可能导致匹配失败，回退到原版时请检查默认渠道。卸载时先恢复启动入口。详见 [桌面说明](desktop/README.md)。

## 可选 MCP 面板

根目录包含插件清单、技能、图标和 stdio 服务。使用支持插件根目录变量的宿主加载，或以 python3.11 和 server.py 的绝对路径注册 stdio 服务。仅使用原生弹窗无需安装 MCP 服务。桌面插件面板和侧栏共用账户与中转配置。在面板中点击渠道即可创建空会话，模型由客户端原生菜单选择。新增或删除中转后，完全退出再启动客户端以更新已加载的渠道。CLI 的 channel_select 会修改默认渠道。请勿提交密钥或本地配置。

## 测试

使用 Node.js 22 或更高版本运行 `node desktop/test.js`，使用 Python 3.11 运行 `python3.11 desktop/test_proxy.py`。测试覆盖弹窗选择、取消、重复点击、导航清理，以及桌面启动参数与 CLI 配置的隔离，不调用真实模型。
