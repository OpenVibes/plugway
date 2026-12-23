package com.openvibes.plugway.logic

/** Ready-to-paste setup for each agent, the same as the web app's. */
object Setup {
    data class Agent(val id: String, val name: String, val how: String, val text: (address: String, key: String) -> String)

    val agents = listOf(
        Agent("claude-code", "Claude Code", "Run this once in a terminal.") { a, k ->
            "claude mcp add --transport http -s user plugway $a --header \"Authorization: Bearer $k\""
        },
        Agent("codex", "Codex", "Add this to ~/.codex/config.toml.") { a, k ->
            "[mcp_servers.plugway]\nurl = \"$a\"\nhttp_headers = { Authorization = \"Bearer $k\" }"
        },
        Agent("gemini", "Gemini CLI", "Put this into ~/.gemini/settings.json.") { a, k -> entry("mcpServers", "\"httpUrl\": \"$a\"", k) },
        Agent("antigravity", "Antigravity", "Put this into ~/.gemini/config/mcp_config.json.") { a, k -> entry("mcpServers", "\"serverUrl\": \"$a\"", k) },
        Agent("opencode", "OpenCode", "Put this into ~/.config/opencode/opencode.json.") { a, k ->
            entry("mcp", "\"type\": \"remote\",\n      \"url\": \"$a\",\n      \"enabled\": true", k)
        },
        Agent("other", "Anything else", "Any MCP client that speaks streamable HTTP.") { a, k -> "Address: $a\nHeader:  Authorization: Bearer $k" },
    )

    private fun entry(group: String, fields: String, key: String) =
        "{\n  \"$group\": {\n    \"plugway\": {\n      $fields,\n      \"headers\": { \"Authorization\": \"Bearer $key\" }\n    }\n  }\n}"
}
