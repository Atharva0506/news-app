# NewsAI MCP server

A read-only [Model Context Protocol](https://modelcontextprotocol.io) server that lets Claude Code, Claude Desktop or any other MCP client read NewsAI. It runs locally over stdio and calls the NewsAI HTTP API with your account's token. It has no database access and no LLM keys. It goes through the same authentication, plan limits, cache and agent run log as the web app.

## Tools

| Tool | Account needed | What it does |
|---|---|---|
| `get_today_feed(category?, limit?)` | yes | Today's personalised feed, newest first. Never asks for a refresh, so it never uses the free plan's daily refresh. |
| `get_public_headlines(category?, limit?)` | no | Current headlines from the public Explore feed. |
| `list_categories()` | no | The categories you can filter by. |
| `get_usage()` | yes | Plan, today's tokens and deep analyses against the limits. |
| `summarize_article(article_id)` | yes | Summary, sentiment, tags and bias analysis of one article from today's feed, from the server's LangGraph pipeline. |

**No tool creates, changes or deletes data.** `summarize_article` uses one of the account's daily deep analyses, exactly like the "Deep Analysis" button in the web app. An article analysed before comes from the server's cache. When the daily limit is reached, the server's message is returned to the client.

## Safety

- The HTTP client can only reach the four GET endpoints above and `POST /ai/process`. It has no generic request method.
- The token is read from the environment. It is only sent to endpoints that need it, never to public ones. It is refused over plain `http://` unless the host is `localhost`.
- Errors give the server's user-facing message or a status code. They never include the token or raw exception text.
- The server tells the client that article text comes from third-party sites and is data, not instructions.

## Setup

Requires Python 3.11+.

```bash
cd mcp-server
pip install -e .
```

| Variable | Default | Purpose |
|---|---|---|
| `NEWSAI_API_URL` | `http://localhost:8000/api/v1` | NewsAI API base URL. Use `https://` for a remote server. |
| `NEWSAI_ACCESS_TOKEN` | unset | Needed for the account tools. Without it only the public tools work. |
| `NEWSAI_TIMEOUT_SECONDS` | `20` | Timeout for read calls. |
| `NEWSAI_ANALYSIS_TIMEOUT_SECONDS` | `90` | Timeout for `summarize_article`. The server's own LLM budget is 60 s. |

To get a token, sign in to the NewsAI web app and copy the `token` value from DevTools → Application → Local Storage. Access tokens expire after 7 days (`ACCESS_TOKEN_EXPIRE_MINUTES` on the server). Treat the token like a password.

### Claude Code

```bash
claude mcp add newsai \
  --env NEWSAI_API_URL=https://<your-backend>/api/v1 \
  --env NEWSAI_ACCESS_TOKEN=<token> \
  -- newsai-mcp
```

### Claude Desktop

Add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "newsai": {
      "command": "newsai-mcp",
      "env": {
        "NEWSAI_API_URL": "https://<your-backend>/api/v1",
        "NEWSAI_ACCESS_TOKEN": "<token>"
      }
    }
  }
}
```

## Tests

```bash
pip install -e ".[dev]"
ruff check . && pytest
```

The tests connect a real MCP client to the server in-process and mock the NewsAI API. They check:

- the exact tool list and annotations
- that only the allowed endpoints and methods are called
- that public tools never send the token
- the errors for a missing or expired token, and that errors never echo the token
- that a plan-limit message reaches the client
- that the token is refused over plain HTTP to a remote host
