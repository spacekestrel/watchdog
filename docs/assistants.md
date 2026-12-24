# Connect your own AI assistant

[Watchdog Desktop](../README.md) · [Manual proxy setup](manual-setup.md) · [User guide](guide.md)

> 🐕 “Finally. Another intelligent being on this computer.” — Cheems

Assistant access is optional and off by default. Watchdog connects to an assistant you already use. It includes no AI model or credits. Your provider’s pricing applies.

Run this command in your terminal.

```sh
watchdog ai setup
```

The wizard checks which clients are on your PATH, shows the files it can edit and asks for permission. Close the clients you select, choose numbers such as `1 4` for Codex and the skill, then review and confirm. Restart those clients afterwards. Press Enter at the client choice for manual tool access only.

Try these in your assistant once you’ve enabled the relevant tools.

| Ask | What Watchdog does |
| --- | --- |
| “Why was my connection slow yesterday?” | Reports yesterday’s local calendar day, including median and peak latency, failed checks, DNS trouble and offline samples. Missing measurements stay unknown. |
| “Check three German alternatives. Keep my connection.” | Tests up to three unmetered alternatives and checks the actual exit country. |
| “Connect to the fastest of three German alternatives.” | Races the candidates, then rechecks the winner during the switch. Speed tests can use up to 64 MiB per server. |
| “Import proxies.txt as residential SOCKS5. Keep only the working ones.” | Checks the private file and reports passed, failed, duplicate and saved counts. Your selection stays in place. |

**Start read-only.** The wizard suggests statistics and diagnosis. Testing, switching and imports need separate grants. A speed race with a switch needs both testing and switching. AI tests and switches skip profiles **marked** metered. Watchdog cannot detect your billing plan. Configure and start the first connection in the dashboard.

**Keep passwords local.** Enabling imports creates `~/Downloads/Watchdog` with private permissions. Place `proxies.txt` there yourself, one proxy per line. Only give the assistant the filename. Use a regular UTF-8 file up to 4 MiB and 512 entries. Links and nested paths are refused. A malformed entry stops the import. Connection failures and duplicates are skipped. Imports default to metered, skip speed samples and use the dashboard’s shared proxy group. Remove the original file yourself when you’re done with it.

**Check or revoke access.** Run `watchdog ai status` to review grants. Run `watchdog ai disable` before changing grants or rolling back to a build without AI. This blocks new tool calls, including from open sessions. It detaches matching entries and keeps modified ones for manual review. A running operation can finish. Uninstall also detaches integrations. Your inbox stays yours.

## Assistant settings

The wizard offers the following standard per-user destinations. Existing Watchdog entries, links and invalid settings are left alone. Custom client paths can use manual MCP setup.

| Option | Integration |
| --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `~/.codex/config.toml` |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `~/.claude.json` |
| [Gemini CLI](https://geminicli.com/docs/tools/mcp-server/) | `~/.gemini/settings.json` |
| [Watchdog skill](../skills/watchdog/SKILL.md) | `~/.agents/skills/watchdog/SKILL.md`, also available for manual installation |
| [Ollama](https://docs.ollama.com/api/generate) | Pick an existing local model for `watchdog ai ask` |

## Manual client setup

Use this route if you prefer to edit the client configuration yourself. **Watchdog only needs these steps for assistant control.** The [normal proxy setup](manual-setup.md) works independently.

1. Run `watchdog ai setup`. Leave the client selection blank and press Enter. Review the grants, then confirm. This allows manual MCP access without writing to any assistant configuration files.
2. Run `watchdog ai tools` to see your enabled tools. Use `printf '%s\n' "$HOME/.local/bin/watchdog"` to find your absolute launcher path.
3. Close the client and add the matching example below. Replace `/home/alex` with your home directory. Merge the Watchdog entry into existing settings and keep unrelated keys intact.

**Codex** uses a TOML table in `~/.codex/config.toml`.

```toml
[mcp_servers.watchdog]
command = "/home/alex/.local/bin/watchdog"
args = ["ai", "mcp"]
tool_timeout_sec = 300
```

**Claude Code** uses a user-level entry in `~/.claude.json`.

```json
{
  "mcpServers": {
    "watchdog": {
      "type": "stdio",
      "command": "/home/alex/.local/bin/watchdog",
      "args": ["ai", "mcp"]
    }
  }
}
```

**Gemini CLI** uses `~/.gemini/settings.json`.

```json
{
  "mcpServers": {
    "watchdog": {
      "command": "/home/alex/.local/bin/watchdog",
      "args": ["ai", "mcp"]
    }
  }
}
```

Restart the client and ask for Watchdog’s connection status. If the status tool is missing, check `watchdog ai status` for the `read` permission. When removing a manual connection, run `watchdog ai disable` and delete the entry you added yourself.

**Optional skill.** For a client that reads `~/.agents/skills`, copy the [Watchdog skill](../skills/watchdog/SKILL.md) to `~/.agents/skills/watchdog/SKILL.md`. Keep any existing skill intact. The skill describes how to operate the tools. It grants no permissions.

For another [MCP client](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports), use the absolute path to `~/.local/bin/watchdog` as the command and `["ai","mcp"]` as arguments. Watchdog communicates over standard input and output and opens no listening port for assistants. Use `watchdog ai tools` for the enabled tool names and argument schemas. Switching and testing take up to eight alternatives per call. Large imports can exceed a client’s timeout. Check the Servers tab before retrying.

All assistant interfaces share the same grants. MCP and `ai call` can perform granted operations without a second prompt. Keep client approval prompts enabled. There are no tools for deletion, sharing credentials, changing permissions or running arbitrary commands. These controls cover Watchdog’s assistant tools only. An assistant with separate shell or file access can still read your files or operate the ordinary CLI. A remote assistant may send your chat and returned statistics to its provider.

## Local language control

For local language control, start Ollama and choose a downloaded model that supports [structured output](https://docs.ollama.com/capabilities/structured-outputs). Watchdog sends only your request and the permitted tool definitions to `127.0.0.1:11434`. It filters models marked remote or cloud, validates the proposed operation and formats results itself. Never put secrets into prompts or shell history. Use `--preview` to see the plan. Network tests, imports and switches require terminal confirmation in `ai ask`.

```sh
watchdog ai ask "What happened yesterday?"
watchdog ai ask --preview "Connect to the fastest of three German alternatives"
watchdog ai ask "Import proxies.txt as metered SOCKS5"
```

## Scripting

Scripts can use the four read-only JSON views even with assistant access off. These omit hostnames, raw labels, exit IPs, provider URLs, log messages and credentials. `ai call` uses the same grants and input validation as MCP. Errors are JSON objects with an `error` field and a nonzero exit code.

```sh
watchdog status --json
watchdog rank --json
watchdog history --json --period yesterday
watchdog doctor --json
printf '%s\n' '{"country":"DE","limit":5}' | watchdog ai call watchdog_servers
```
