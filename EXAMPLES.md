# Examples

Practical examples based on the current `copilot_proxy.py` and `proxy.sh` behavior.

## 1. Health Check

```bash
curl -sS http://localhost:4141/health | python3 -m json.tool
```

## 2. List Models

```bash
curl -sS http://localhost:4141/v1/models | python3 -m json.tool
```

## 3. OpenAI-Style Chat Completion

```bash
curl -sS http://localhost:4141/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "claude-sonnet-4.5",
    "messages": [
      {"role": "user", "content": "Say hello in one short sentence."}
    ],
    "max_tokens": 80
  }' | python3 -m json.tool
```

## 4. Anthropic-Style Messages

```bash
curl -sS http://localhost:4141/v1/messages \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "claude-sonnet-4.5",
    "messages": [
      {"role": "user", "content": "Give 3 bullet points about clean code."}
    ],
    "max_tokens": 120
  }' | python3 -m json.tool
```

## 5. Python Example (urllib)

```python
#!/usr/bin/env python3
import json
import urllib.request

url = "http://localhost:4141/v1/chat/completions"
payload = {
    "model": "claude-sonnet-4.5",
    "messages": [{"role": "user", "content": "Reply with OK"}],
    "max_tokens": 20,
}

req = urllib.request.Request(
    url,
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
)

with urllib.request.urlopen(req, timeout=30) as resp:
    data = json.loads(resp.read().decode())

print(data["choices"][0]["message"]["content"])
```

## 6. Claude Code Env Example

```bash
export ANTHROPIC_BASE_URL=http://localhost:4141
export ANTHROPIC_AUTH_TOKEN=sk-dummy
export ANTHROPIC_MODEL=claude-sonnet-4.5
claude
```

## 7. Wrapper Script Usage

```bash
./proxy.sh start
./proxy.sh status
./proxy.sh logs
./proxy.sh test
./proxy.sh stop
```
