# Quick Start

Use this guide for the fastest path to running the local Copilot proxy.

## 1. Enter the Folder

```bash
cd copilot-proxy
```

## 2. Start the Proxy

```bash
./proxy.sh start
```

What to expect:
- If auth is already valid, proxy becomes healthy quickly.
- If auth is required, follow the device authorization prompt shown in logs/status.

## 3. Check Status

```bash
./proxy.sh status
```

A healthy state shows:
- Proxy running status
- URL (`http://localhost:4141`)
- Model list from `/v1/models`

## 4. Verify Endpoints

```bash
curl -fsS http://localhost:4141/health
curl -fsS http://localhost:4141/v1/models
```

## 5. Configure Claude Code

```bash
export ANTHROPIC_BASE_URL=http://localhost:4141
export ANTHROPIC_AUTH_TOKEN=sk-dummy
export ANTHROPIC_MODEL=claude-sonnet-4.5
```

Then launch Claude Code normally.

## 6. Useful Commands

```bash
./proxy.sh logs      # Follow runtime logs
./proxy.sh restart   # Restart proxy
./proxy.sh test      # Run endpoint smoke tests
./proxy.sh stop      # Stop proxy
```

## Common Fixes

Proxy reports running but requests fail:

```bash
./proxy.sh logs
```

Port conflict on startup:

```bash
lsof -i :4141
```

Auth problems:
- Complete device login flow if prompted
- Restart after auth: `./proxy.sh restart`
