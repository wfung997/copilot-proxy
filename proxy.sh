#!/usr/bin/env bash
# Simple wrapper for the Python Copilot Proxy
# Provides start/stop/status/test commands

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROXY_SCRIPT="${SCRIPT_DIR}/copilot_proxy.py"
PID_FILE="/tmp/copilot-proxy-python.pid"
LOG_FILE="/tmp/copilot-proxy-python.log"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log_info() { echo -e "${YELLOW}$1${NC}"; }
log_ok()   { echo -e "${GREEN}$1${NC}"; }
log_err()  { echo -e "${RED}$1${NC}"; }

cmd_start() {
    log_info "Starting Python Copilot Proxy..."

    if [[ -f "${PID_FILE}" ]]; then
        old_pid=$(cat "${PID_FILE}")
        if kill -0 "${old_pid}" 2>/dev/null; then
            log_err "Proxy already running (PID: ${old_pid})"
            exit 1
        fi
        rm -f "${PID_FILE}"
    fi

    nohup python3 "${PROXY_SCRIPT}" > "${LOG_FILE}" 2>&1 &
    PROXY_PID=$!
    echo "${PROXY_PID}" > "${PID_FILE}"

    log_ok "Proxy started (PID: ${PROXY_PID})"
    log_info "Log file: ${LOG_FILE}"
    log_info "Waiting for proxy to be ready..."

    for i in {1..30}; do
        if ! kill -0 "${PROXY_PID}" 2>/dev/null; then
            rm -f "${PID_FILE}"
            log_err "Proxy process exited before becoming ready"
            log_info "Last log lines:"
            tail -n 30 "${LOG_FILE}" 2>/dev/null || true
            exit 1
        fi

        if curl -fsS http://localhost:4141/health >/dev/null 2>&1; then
            log_ok "✓ Proxy is ready!"
            echo ""
            echo "URL: http://localhost:4141"
            echo "Models: http://localhost:4141/v1/models"
            exit 0
        fi
        sleep 1
    done

    if grep -q "GitHub device auth required" "${LOG_FILE}" 2>/dev/null; then
        auth_line=$(grep "GitHub device auth required" "${LOG_FILE}" | tail -n 1)
        log_info "Proxy is waiting for GitHub device authorization"
        echo "${auth_line}" | sed -E 's/^.*GitHub device auth required: //'
        log_info "After authorizing, run: $0 status"
        exit 0
    fi

    log_err "Proxy did not become ready in time"
    log_info "Check logs: ${LOG_FILE}"
    exit 1
}

cmd_stop() {
    log_info "Stopping Python Copilot Proxy..."

    if [[ ! -f "${PID_FILE}" ]]; then
        log_err "No PID file found"
        exit 1
    fi

    old_pid=$(cat "${PID_FILE}")
    if ! kill -0 "${old_pid}" 2>/dev/null; then
        log_err "Process not running (stale PID file)"
        rm -f "${PID_FILE}"
        exit 1
    fi

    kill "${old_pid}"
    rm -f "${PID_FILE}"
    log_ok "Proxy stopped"
}

cmd_status() {
    log_info "Checking Python Copilot Proxy status..."

    _health_ok=false
    if curl -fsS http://localhost:4141/health >/dev/null 2>&1; then
        _health_ok=true
    fi

    if [[ -f "${PID_FILE}" ]]; then
        pid=$(cat "${PID_FILE}")
        if kill -0 "${pid}" 2>/dev/null; then
            log_ok "✓ Proxy is running (PID: ${pid})"
        else
            log_err "✗ Proxy is not running (stale PID file)"
            rm -f "${PID_FILE}"
        fi
    elif [[ "${_health_ok}" == true ]]; then
        log_ok "✓ Proxy is running (no PID file — started externally)"
    else
        log_err "✗ Proxy is not running"
    fi

    echo ""
    echo "URL: http://localhost:4141"
    echo "Log: ${LOG_FILE}"
    echo ""

    if [[ "${_health_ok}" == true ]]; then
        log_ok "✓ Proxy is responding to health checks"
        echo ""
        log_info "Available models:"
        curl -fsS http://localhost:4141/v1/models | python3 -c "
import sys, json
data = json.load(sys.stdin)
models = data.get('data', [])
for m in models:
    print('  -', m['id'])
" 2>/dev/null || echo "  (Could not parse models)"
    else
        if [[ -f "${LOG_FILE}" ]] && grep -q "GitHub device auth required" "${LOG_FILE}" 2>/dev/null; then

            log_info "• Proxy is waiting for GitHub device authorization"
            auth_line=$(grep "GitHub device auth required" "${LOG_FILE}" | tail -n 1)
            echo "${auth_line}" | sed -E 's/^.*GitHub device auth required: //'
        else
            log_err "✗ Proxy is not responding"
        fi
    fi
}

cmd_test() {
    log_info "Running proxy tests..."
    python3 "${SCRIPT_DIR}/test_proxy.py"
}

cmd_logs() {
    if [[ ! -f "${LOG_FILE}" ]]; then
        log_err "Log file not found: ${LOG_FILE}"
        exit 1
    fi
    tail -f "${LOG_FILE}"
}

cmd_restart() {
    log_info "Restarting Python Copilot Proxy..."
    cmd_stop 2>/dev/null || true
    sleep 2
    cmd_start
}

# Main command router
COMMAND="${1:-help}"

case "${COMMAND}" in
    start)
        cmd_start
        ;;
    stop)
        cmd_stop
        ;;
    status|check)
        cmd_status
        ;;
    restart)
        cmd_restart
        ;;
    test)
        cmd_test
        ;;
    logs)
        cmd_logs
        ;;
    help|--help|-h)
        echo "Python Copilot Proxy Management"
        echo ""
        echo "Usage: $0 <command>"
        echo ""
        echo "Commands:"
        echo "  start      Start the proxy"
        echo "  stop       Stop the proxy"
        echo "  restart    Restart the proxy"
        echo "  status     Check proxy status"
        echo "  test       Run proxy tests"
        echo "  logs       Tail proxy logs"
        echo "  help       Show this help"
        ;;
    *)
        log_err "Unknown command: ${COMMAND}"
        echo "Run '$0 help' for usage"
        exit 1
        ;;
esac
