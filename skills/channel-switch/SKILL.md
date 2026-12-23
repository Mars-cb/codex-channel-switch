---
name: channel-switch
description: Manage Codex model providers and switch channels in the desktop app or CLI.
---

For graphical desktop use, call channel_open_panel. In the main desktop profile, let the user choose an existing provider and create a named empty chat from the panel. Never use channel_select for this desktop workflow. The desktop panel does not change the default provider or require restarting between chats. In CLI or when the panel cannot render, call channel_list and present available providers and their models. Switch only when the user explicitly identifies the intended provider and model, then call channel_select. To add a provider, collect its ID, display name, HTTPS base URL, model, and the name of an existing API key environment variable, then call channel_add. Never ask for, expose, or send the API key in a tool argument. Explain that the variable must exist in the Codex process environment. The tools operate on the current CODEX_HOME, falling back to ~/.codex. CLI configuration changes apply to fresh processes. Never automatically restart, log out, or edit auth.json.
