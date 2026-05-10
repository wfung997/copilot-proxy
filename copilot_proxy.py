#!/usr/bin/env python3
"""
GitHub Copilot API Proxy - Pure Python Implementation

A standalone Python proxy that exposes GitHub Copilot as an OpenAI-compatible API.
No admin access required - can be installed in user space.

Usage:
    python copilot_proxy.py --port 4141

    # Or as a module
    from copilot_proxy import CopilotProxy
    proxy = CopilotProxy(port=4141)
    proxy.start()
"""

import argparse
import json
import logging
import os
import sys
import time
import ssl
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Dict, Optional, List, Any
import webbrowser
import socket

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class CopilotAuthenticator:
    """Handles GitHub Copilot authentication via device flow."""

    GITHUB_DEVICE_CODE_URL = "https://github.com/login/device/code"
    GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
    COPILOT_TOKEN_URL = "https://api.github.com/copilot_internal/v2/token"
    EDITOR_VERSION = "vscode/1.85.1"
    EDITOR_PLUGIN_VERSION = "copilot-chat/0.22.4"
    USER_AGENT = "GitHubCopilotChat/0.22.4"
    COPILOT_INTEGRATION_ID = "vscode-chat"

    @staticmethod
    def _detect_ca_bundle() -> Optional[str]:
        """Detect a CA bundle path for Python/OpenSSL TLS validation."""
        for env_var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
            env_path = os.environ.get(env_var)
            if env_path and Path(env_path).exists():
                return env_path

        try:
            import certifi
            certifi_path = certifi.where()
            if certifi_path and Path(certifi_path).exists():
                return certifi_path
        except Exception:
            pass

        common_paths = [
            "/etc/ssl/cert.pem",                       # macOS
            "/etc/ssl/certs/ca-certificates.crt",      # Debian/Ubuntu
            "/etc/pki/tls/certs/ca-bundle.crt",        # RHEL/CentOS
            "/etc/ssl/ca-bundle.pem",                  # openSUSE
        ]
        for path in common_paths:
            if Path(path).exists():
                return path

        return None

    @classmethod
    def _create_ssl_context(cls) -> ssl.SSLContext:
        """Create SSL context with best-effort CA bundle detection."""
        ca_bundle = cls._detect_ca_bundle()
        if ca_bundle:
            logger.debug(f"Using CA bundle for TLS verification: {ca_bundle}")
            return ssl.create_default_context(cafile=ca_bundle)

        logger.warning(
            "Could not detect a CA bundle path. Falling back to Python defaults. "
            "If TLS errors occur, install 'certifi' or set SSL_CERT_FILE."
        )
        return ssl.create_default_context()

    def __init__(self, config_dir: Optional[Path] = None):
        """Initialize authenticator with config directory."""
        self.config_dir = config_dir or Path.home() / ".copilot-proxy"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.token_file = self.config_dir / "tokens.json"
        self.ssl_context = self._create_ssl_context()
        self.github_token: Optional[str] = None
        self.copilot_token: Optional[str] = None
        self.copilot_token_expires: Optional[datetime] = None

    def load_tokens(self) -> bool:
        """Load saved tokens from disk."""
        if not self.token_file.exists():
            return False

        try:
            with open(self.token_file, 'r') as f:
                data = json.load(f)
                self.github_token = data.get('github_token')
                self.copilot_token = data.get('copilot_token')
                expires_str = data.get('copilot_token_expires')
                if expires_str:
                    self.copilot_token_expires = datetime.fromisoformat(expires_str)
                return self.github_token is not None
        except Exception as e:
            logger.error(f"Error loading tokens: {e}")
            return False

    def save_tokens(self):
        """Save tokens to disk."""
        data = {
            'github_token': self.github_token,
            'copilot_token': self.copilot_token,
            'copilot_token_expires': self.copilot_token_expires.isoformat() if self.copilot_token_expires else None
        }
        with open(self.token_file, 'w') as f:
            json.dump(data, f, indent=2)
        # Secure the file
        os.chmod(self.token_file, 0o600)

    def request_device_code(self) -> Dict[str, Any]:
        """Request device code from GitHub."""
        data = urllib.parse.urlencode({
            'client_id': 'Iv1.b507a08c87ecfe98',  # GitHub Copilot client ID
            'scope': 'read:user'
        }).encode()

        req = urllib.request.Request(
            self.GITHUB_DEVICE_CODE_URL,
            data=data,
            headers={
                'Accept': 'application/json',
                'Content-Type': 'application/x-www-form-urlencoded'
            }
        )

        with urllib.request.urlopen(req, context=self.ssl_context) as response:
            return json.loads(response.read().decode())

    def poll_for_token(self, device_code: str, interval: int = 5) -> Optional[str]:
        """Poll GitHub for access token."""
        data = urllib.parse.urlencode({
            'client_id': 'Iv1.b507a08c87ecfe98',
            'device_code': device_code,
            'grant_type': 'urn:ietf:params:oauth:grant-type:device_code'
        }).encode()

        while True:
            req = urllib.request.Request(
                self.GITHUB_TOKEN_URL,
                data=data,
                headers={
                    'Accept': 'application/json',
                    'Content-Type': 'application/x-www-form-urlencoded'
                }
            )

            try:
                with urllib.request.urlopen(req, context=self.ssl_context) as response:
                    result = json.loads(response.read().decode())

                    if 'access_token' in result:
                        return result['access_token']
                    elif result.get('error') == 'authorization_pending':
                        logger.info("Waiting for authorization...")
                        time.sleep(interval)
                    elif result.get('error') == 'slow_down':
                        interval += 5
                        time.sleep(interval)
                    else:
                        logger.error(f"Authentication error: {result}")
                        return None
            except Exception as e:
                logger.error(f"Error polling for token: {e}")
                time.sleep(interval)

    def get_copilot_token(self) -> Optional[str]:
        """Get Copilot API token using GitHub token."""
        if not self.github_token:
            return None

        # Check if we have a valid cached token
        if (self.copilot_token and self.copilot_token_expires and
            datetime.now() < self.copilot_token_expires - timedelta(minutes=5)):
            return self.copilot_token

        # Request new Copilot token
        req = urllib.request.Request(
            self.COPILOT_TOKEN_URL,
            headers={
                'Authorization': f'token {self.github_token}',
                'Accept': 'application/json',
                'Editor-Version': self.EDITOR_VERSION,
                'Editor-Plugin-Version': self.EDITOR_PLUGIN_VERSION,
                'User-Agent': self.USER_AGENT,
                'Copilot-Integration-Id': self.COPILOT_INTEGRATION_ID,
            }
        )

        try:
            with urllib.request.urlopen(req, context=self.ssl_context) as response:
                result = json.loads(response.read().decode())
                self.copilot_token = result.get('token')
                # Token expires in ~30 minutes, but we'll refresh earlier
                self.copilot_token_expires = datetime.now() + timedelta(minutes=25)
                self.save_tokens()
                return self.copilot_token
        except urllib.error.HTTPError as e:
            error_body = ""
            try:
                error_body = e.read().decode()
            except Exception:
                error_body = ""

            if e.code == 401:
                logger.error("GitHub token rejected while requesting Copilot token (401). Re-authentication is required.")
                self.github_token = None
                self.copilot_token = None
                self.copilot_token_expires = None
                self.save_tokens()
            elif e.code == 403:
                logger.error(
                    "Copilot token request forbidden (403). "
                    "Your GitHub account may not have Copilot access or org policy may block it."
                )
            else:
                logger.error(f"Error getting Copilot token: HTTP {e.code}")

            if error_body:
                logger.error(f"Copilot token error body: {error_body}")
            return None
        except Exception as e:
            logger.error(f"Error getting Copilot token: {e}")
            return None

    def authenticate(self) -> bool:
        """Perform full authentication flow."""
        # Try loading existing tokens
        if self.load_tokens():
            # Verify token works
            if self.get_copilot_token():
                logger.info("✓ Loaded existing authentication")
                return True
            if self.github_token:
                logger.warning(
                    "Loaded GitHub authentication, but Copilot token is not currently available. "
                    "Proxy will start and retry token retrieval on demand."
                )
                return True
            logger.warning("Existing tokens invalid, re-authenticating...")

        # Start device flow
        logger.info("Starting GitHub authentication...")
        device_info = self.request_device_code()

        user_code = device_info['user_code']
        verification_uri = device_info['verification_uri']

        print(f"\n{'='*60}")
        print(f"GitHub Authentication Required")
        print(f"{'='*60}")
        print(f"\n1. Visit: {verification_uri}")
        print(f"2. Enter code: {user_code}")
        print(f"\nOpening browser automatically...")
        print(f"{'='*60}\n")
        logger.info(
            f"GitHub device auth required: visit {verification_uri} and enter code {user_code}"
        )

        # Try to open browser
        try:
            webbrowser.open(verification_uri)
        except Exception as e:
            logger.warning(f"Could not open browser: {e}")

        # Poll for token
        self.github_token = self.poll_for_token(
            device_info['device_code'],
            device_info.get('interval', 5)
        )

        if not self.github_token:
            logger.error("❌ Authentication failed")
            return False

        logger.info("✓ GitHub authentication successful")

        # Persist GitHub token even if Copilot token is not immediately available.
        self.save_tokens()

        # Get Copilot token (best effort, will retry later if unavailable)
        if self.get_copilot_token():
            logger.info("✓ Copilot token obtained")
        else:
            logger.warning("⚠ Could not get Copilot token yet; proxy will retry automatically on requests")

        return True


class CopilotAPIClient:
    """Client for making requests to GitHub Copilot API."""

    COPILOT_API_BASE = "https://api.githubcopilot.com"

    def __init__(self, authenticator: CopilotAuthenticator, default_model: str = "claude-sonnet-4.5"):
        """Initialize client with authenticator."""
        self.authenticator = authenticator
        self.ssl_context = authenticator.ssl_context
        self.default_model = default_model
        self._models_cache: Optional[List[Dict[str, Any]]] = None
        self._models_cache_time: Optional[datetime] = None
        self._cache_duration = timedelta(hours=1)  # Cache models for 1 hour

    def _fetch_models_from_api(self) -> List[Dict[str, Any]]:
        """Fetch available models from Copilot API."""
        token = self.authenticator.get_copilot_token()
        if not token:
            logger.warning("No Copilot token available, using fallback models")
            return self._get_fallback_models()

        try:
            req = urllib.request.Request(
                f"{self.COPILOT_API_BASE}/models",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Editor-Version": "vscode/1.95.0",
                    "Editor-Plugin-Version": "copilot-chat/0.22.4",
                    "User-Agent": "GitHubCopilotChat/0.22.4",
                    "Copilot-Integration-Id": "vscode-chat",
                }
            )

            with urllib.request.urlopen(req, timeout=10, context=self.ssl_context) as response:
                result = json.loads(response.read().decode())
                models = result.get("data", [])
                if models:
                    return models
                logger.warning("Empty models response from API, using fallback")
                return self._get_fallback_models()
        except Exception as e:
            logger.warning(f"Error fetching models from API: {e}, using fallback")
            return self._get_fallback_models()

    @staticmethod
    def _get_fallback_models() -> List[Dict[str, Any]]:
        """Return fallback model list if API fetch fails."""
        return [
            {
                "id": "claude-sonnet-4.5",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "anthropic"
            },
            {
                "id": "claude-sonnet-4-5",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "anthropic"
            },
            {
                "id": "claude-opus-4",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "anthropic"
            },
            {
                "id": "gpt-5-mini",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "openai"
            },
            {
                "id": "gpt-5",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "openai"
            },
            {
                "id": "o3-mini",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "openai"
            }
        ]

    def _get_cached_models(self) -> List[Dict[str, Any]]:
        """Get models with caching."""
        now = datetime.now()

        # Return cached models if still valid
        if (self._models_cache is not None and
            self._models_cache_time is not None and
            now - self._models_cache_time < self._cache_duration):
            return self._models_cache

        # Fetch fresh models
        models = self._fetch_models_from_api()
        self._models_cache = models
        self._models_cache_time = now
        return models

    def _build_alias_map(self) -> Dict[str, str]:
        """Build alias map dynamically from available models."""
        models = self._get_cached_models()
        alias_map = {}

        for model in models:
            model_id = model.get("id", "")
            if not model_id:
                continue

            # Add the model ID itself
            normalized = model_id.strip().lower()
            alias_map[normalized] = model_id

            # Add common variations
            # Handle dots vs dashes (e.g., claude-sonnet-4.5 <-> claude-sonnet-4-5)
            if "." in model_id:
                dashed_version = model_id.replace(".", "-")
                alias_map[dashed_version.lower()] = model_id
            if "-" in model_id and not "." in model_id:
                dotted_version = model_id.replace("-", ".", 1)  # Replace first dash
                alias_map[dotted_version.lower()] = model_id

        return alias_map

    def normalize_model(self, model: str) -> str:
        """Normalize model aliases from Anthropic/OpenAI naming to Copilot-friendly IDs."""
        if not model:
            return self.default_model

        normalized = model.strip().lower()

        # Build dynamic alias map
        alias_map = self._build_alias_map()

        # Handle dated Anthropic model names, e.g. claude-sonnet-4-5-20250929
        # Extract the base model name before the date
        for base_pattern in ["claude-sonnet-4-5", "claude-sonnet-4.5", "claude-opus-4"]:
            if normalized.startswith(base_pattern):
                # Try to find a matching model in the alias map
                if base_pattern in alias_map:
                    return alias_map[base_pattern]

        # Try direct lookup
        result = alias_map.get(normalized, model)
        return result

    def list_models(self) -> List[Dict[str, Any]]:
        """List available models from Copilot API (with caching)."""
        return self._get_cached_models()

    def chat_completion(self, messages: List[Dict], model: str, **kwargs) -> Dict[str, Any]:
        """Create chat completion using Copilot API."""
        token = self.authenticator.get_copilot_token()
        if not token:
            raise Exception("No valid Copilot token available")

        model = self.normalize_model(model)

        # Build request payload
        payload = {
            "messages": messages,
            "model": model,
            "stream": kwargs.get("stream", False),
            "temperature": kwargs.get("temperature", 1.0),
            "max_tokens": kwargs.get("max_tokens", 4096),
        }

        # Add optional parameters
        if "top_p" in kwargs:
            payload["top_p"] = kwargs["top_p"]
        if "n" in kwargs:
            payload["n"] = kwargs["n"]

        # Make request to Copilot
        req = urllib.request.Request(
            f"{self.COPILOT_API_BASE}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Editor-Version": "vscode/1.95.0",
                "Editor-Plugin-Version": "copilot-chat/0.22.4",
                "User-Agent": "GitHubCopilotChat/0.22.4",
                "Copilot-Integration-Id": "vscode-chat",
                "Accept": "application/json"
            }
        )

        try:
            with urllib.request.urlopen(req, timeout=60, context=self.ssl_context) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as e:
            error_body = e.read().decode() if e.fp else str(e)
            logger.error(f"Copilot API error: {e.code} - {error_body}")
            raise Exception(f"Copilot API error: {e.code}")


class ProxyRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the proxy server."""

    # Class-level attributes (set by server)
    copilot_client: CopilotAPIClient = None

    def log_message(self, format, *args):
        """Override to use custom logger."""
        logger.info(f"{self.address_string()} - {format % args}")

    def send_json_response(self, data: Dict, status: int = 200):
        """Send JSON response."""
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def send_error_response(self, message: str, status: int = 500):
        """Send error response."""
        self.send_json_response({
            "error": {
                "message": message,
                "type": "proxy_error",
                "code": status
            }
        }, status)

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        self.end_headers()

    def do_GET(self):
        """Handle GET requests."""
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path

        if path == '/health' or path == '/':
            self.send_json_response({
                "status": "healthy",
                "service": "copilot-proxy",
                "version": "1.0.0"
            })
        elif path == '/v1/models':
            models = self.copilot_client.list_models()
            self.send_json_response({
                "object": "list",
                "data": models
            })
        else:
            self.send_error_response(f"Unknown endpoint: {path}", 404)

    @staticmethod
    def _extract_text_content(content: Any) -> str:
        """Convert Anthropic/OpenAI content payloads into plain text."""
        if isinstance(content, str):
            return content

        if isinstance(content, list):
            text_parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
                elif isinstance(block, str):
                    text_parts.append(block)
            return "\n".join(part for part in text_parts if part)

        return ""

    def _handle_anthropic_messages(self, request_data: Dict[str, Any]):
        """Handle Anthropic-compatible POST /v1/messages requests."""
        messages = request_data.get("messages", [])
        model = request_data.get("model", self.copilot_client.default_model)
        system_prompt = request_data.get("system")

        openai_messages: List[Dict[str, str]] = []

        if system_prompt:
            openai_messages.append({
                "role": "system",
                "content": self._extract_text_content(system_prompt)
            })

        for msg in messages:
            role = msg.get("role", "user")
            content = self._extract_text_content(msg.get("content", ""))
            openai_messages.append({"role": role, "content": content})

        logger.info(
            f"Anthropic messages request - Model: {model}, Messages: {len(openai_messages)}"
        )

        response = self.copilot_client.chat_completion(
            messages=openai_messages,
            model=model,
            temperature=request_data.get("temperature", 1.0),
            max_tokens=request_data.get("max_tokens", 4096),
            top_p=request_data.get("top_p"),
            stream=False,
        )

        choice = (response.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        output_text = message.get("content", "")
        stop_reason = choice.get("finish_reason") or "end_turn"

        usage = response.get("usage") or {}
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        anthropic_response = {
            "id": f"msg_{response.get('id', int(time.time()))}",
            "type": "message",
            "role": "assistant",
            "model": str(response.get("model", model)),
            "content": [{"type": "text", "text": output_text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            },
        }

        self.send_json_response(anthropic_response)

    def do_POST(self):
        """Handle POST requests."""
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path

        if path == '/v1/chat/completions':
            try:
                # Read request body
                content_length = int(self.headers.get('Content-Length', 0))
                body = self.rfile.read(content_length).decode()
                request_data = json.loads(body)

                # Extract parameters
                messages = request_data.get('messages', [])
                model = request_data.get('model', 'claude-sonnet-4.5')

                logger.info(f"Chat completion request - Model: {model}, Messages: {len(messages)}")

                # Forward to Copilot
                response = self.copilot_client.chat_completion(
                    messages=messages,
                    model=model,
                    temperature=request_data.get('temperature', 1.0),
                    max_tokens=request_data.get('max_tokens', 4096),
                    top_p=request_data.get('top_p'),
                    stream=request_data.get('stream', False)
                )

                self.send_json_response(response)

            except Exception as e:
                logger.error(f"Error processing chat completion: {e}", exc_info=True)
                self.send_error_response(str(e))
        elif path == '/v1/messages':
            try:
                content_length = int(self.headers.get('Content-Length', 0))
                body = self.rfile.read(content_length).decode()
                request_data = json.loads(body)
                self._handle_anthropic_messages(request_data)
            except Exception as e:
                logger.error(f"Error processing Anthropic messages request: {e}", exc_info=True)
                self.send_error_response(str(e))
        else:
            self.send_error_response(f"Unknown endpoint: {path}", 404)


class CopilotProxy:
    """Main proxy server class."""

    def __init__(self, host: str = "127.0.0.1", port: int = 4141, config_dir: Optional[Path] = None, default_model: str = "claude-sonnet-4.5"):
        """Initialize proxy server."""
        self.host = host
        self.port = port
        self.default_model = default_model
        self.authenticator = CopilotAuthenticator(config_dir)
        self.client = CopilotAPIClient(self.authenticator, default_model)
        self.server: Optional[HTTPServer] = None

    def check_port_available(self) -> bool:
        """Check if port is available."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((self.host, self.port))
            return True
        except OSError:
            return False
        finally:
            sock.close()

    def start(self):
        """Start the proxy server."""
        logger.info("🚀 Starting GitHub Copilot Proxy")

        # Check port availability
        if not self.check_port_available():
            logger.error(f"❌ Port {self.port} is already in use")
            logger.info("💡 Try stopping existing processes or use a different port")
            sys.exit(1)

        # Authenticate
        try:
            if not self.authenticator.authenticate():
                logger.error("❌ Authentication failed")
                sys.exit(1)
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                logger.error("❌ TLS certificate verification failed during authentication")
                logger.error(
                    "Fix options: 1) install certifi (pip install certifi), "
                    "2) set SSL_CERT_FILE to your CA bundle path, "
                    "3) if using python.org macOS installer, run Install Certificates.command"
                )
            raise

        # Setup handler
        ProxyRequestHandler.copilot_client = self.client

        # Create server
        self.server = HTTPServer((self.host, self.port), ProxyRequestHandler)

        print(f"\n{'='*60}")
        print(f"✓ GitHub Copilot Proxy Running")
        print(f"{'='*60}")
        print(f"\n📍 URL: http://{self.host}:{self.port}")
        print(f"📊 Health: http://{self.host}:{self.port}/health")
        print(f"📋 Models: http://{self.host}:{self.port}/v1/models")
        print(f"\n🔧 Configure Claude Code:")
        print(f'   ANTHROPIC_BASE_URL=http://{self.host}:{self.port}')
        print(f'   ANTHROPIC_AUTH_TOKEN=sk-dummy')
        print(f'   ANTHROPIC_MODEL={self.default_model}')
        print(f"\n{'='*60}\n")
        print("Press Ctrl+C to stop\n")

        try:
            self.server.serve_forever()
        except KeyboardInterrupt:
            logger.info("\n👋 Shutting down proxy...")
            self.server.shutdown()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="GitHub Copilot API Proxy - Pure Python Implementation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Start proxy on default port
  python copilot_proxy.py

  # Start on custom port
  python copilot_proxy.py --port 8080

  # Use custom config directory
  python copilot_proxy.py --config-dir ~/.my-copilot
        """
    )

    parser.add_argument(
        '--host',
        default='127.0.0.1',
        help='Host to bind to (default: 127.0.0.1)'
    )

    parser.add_argument(
        '--port',
        type=int,
        default=4141,
        help='Port to listen on (default: 4141)'
    )

    parser.add_argument(
        '--config-dir',
        type=Path,
        help='Configuration directory (default: ~/.copilot-proxy)'
    )

    parser.add_argument(
        '--model',
        default='claude-sonnet-4.5',
        help='Default model to use (default: claude-sonnet-4.5)'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    proxy = CopilotProxy(
        host=args.host,
        port=args.port,
        config_dir=args.config_dir,
        default_model=args.model
    )

    proxy.start()


if __name__ == '__main__':
    main()
