# GitHub Copilot Proxy (Python)

A lightweight Python proxy that exposes GitHub Copilot as an OpenAI-compatible API endpoint for local tools.

This implementation is based on:
- `copilot_proxy.py` (proxy server + auth + model routing)
- `proxy.sh` (start/stop/status/test/log lifecycle wrapper)

## What It Provides

- Pure Python implementation using stdlib HTTP server
- GitHub device-flow authentication with local token persistence
- OpenAI-compatible endpoints for model listing and chat completions
- Anthropic-compatible `/v1/messages` bridge
- Shell wrapper for day-to-day operations

## Project Files

- `copilot_proxy.py`: main proxy implementation
- `proxy.sh`: operational wrapper (`start`, `stop`, `status`, `restart`, `test`, `logs`)
- `test_proxy.py`: lightweight endpoint test script
- `requirements.txt`: optional dependency list
- `QUICKSTART.md`: fastest setup path
- `EXAMPLES.md`: request and integration examples

## Requirements

- Python 3.9+
- `curl`
- GitHub account with Copilot access

Optional but recommended:
- `certifi` (helps with TLS CA bundle detection on some environments)

## Start and Manage the Proxy

From this folder:

```bash
./proxy.sh start
./proxy.sh status
./proxy.sh logs
```

Stop/restart/test:

```bash
./proxy.sh stop
./proxy.sh restart
./proxy.sh test
```

Default runtime paths used by `proxy.sh`:
- PID: `/tmp/copilot-proxy-python.pid`
- Log: `/tmp/copilot-proxy-python.log`

## API Endpoints

Default host/port: `127.0.0.1:4141`

- `GET /health`
- `GET /v1/models`
- `POST /v1/chat/completions`
- `POST /v1/messages` (Anthropic-style payload translated to OpenAI-style request)

## Authentication Flow

On first run, the proxy performs GitHub device authentication and stores tokens in:

- `~/.copilot-proxy/tokens.json`

If authorization is pending, `proxy.sh status` reports that state and shows the device auth URL/code message from logs.

## Claude Code Environment Configuration

Example environment values for Claude Code:

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:4141
export ANTHROPIC_AUTH_TOKEN=sk-dummy
export ANTHROPIC_MODEL=claude-sonnet-4.5
```

## ⚠️ Important: GitHub Copilot Terms and Usage

**This proxy is a community tool and is NOT officially supported by GitHub.**

### Legal Considerations

While GitHub's Copilot subscription agreements (Product Specific Terms and Generative AI Services Terms as of 2026) **do not explicitly prohibit** using proxies or API wrappers, there are important considerations:

#### What the Terms Say:
- No explicit ban on API wrappers, proxies, or exposing Copilot endpoints
- Focus on acceptable use, data handling, and responsibility for outputs
- No direct prohibition on "exposing," "proxying," or "wrapping" language

#### Practical Risks:
- **Acceptable Use Policies (AUP)**: Usage is still subject to GitHub's broader terms, including:
  - No excessive or automated requests that abuse the service
  - No interfering with service operation or circumventing rate limits
  - No credential sharing or activity that modifies how Copilot works
- **Account Suspension Risk**: GitHub monitors for abuse patterns and may suspend accounts for:
  - Heavy/automated proxy usage triggering rate limits
  - Unusual access patterns or high-volume requests
  - Token sharing or circumventing intended per-user/IDE experience
- **Unsupported Usage**: This tool uses reverse-engineered endpoints that GitHub does not officially support

#### Recommendations:
1. **Personal Use Only**: Use this proxy for your own development, not as a service for others
2. **Valid Subscription Required**: You must have an active GitHub Copilot subscription
3. **Respect Rate Limits**: Avoid excessive automated requests
4. **Monitor Your Account**: Be aware GitHub may flag unusual access patterns
5. **Production Warning**: Do NOT use for production services or high-volume applications
6. **Review Terms**: Always check the latest [GitHub Terms of Service](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) and [Generative AI Services Terms](https://github.com/customer-terms/github-copilot-product-specific-terms)

**Bottom Line**: While not explicitly prohibited, using this proxy carries practical risk of account restrictions under general abuse provisions. Use responsibly and at your own risk.

For production or commercial use, consider official GitHub API channels or alternatives.

## Troubleshooting

Port already in use:

```bash
lsof -i :4141
```

Proxy not healthy:

```bash
./proxy.sh status
./proxy.sh logs
```

TLS certificate verification failures:
- Install `certifi`, or
- Set `SSL_CERT_FILE` to a valid CA bundle path

No models returned:
- Confirm authentication completed
- Check logs for token or API errors
- Re-run `./proxy.sh restart`
