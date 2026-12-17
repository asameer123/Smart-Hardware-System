#!/bin/bash
# ============================================
#  Smart Hardware — Start Both Servers
#  Usage:  ./start.sh
#  Stop:    Ctrl+C  (stops everything)
# ============================================

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PORT=8000
FRONTEND_PORT=8080
LOG_DIR="$BASE_DIR/.logs"

mkdir -p "$LOG_DIR"

# --- colours ---
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
NC='\033[0m'

# --- stop anything already on our ports ---
free_port() {
    local port=$1
    local pids
    pids=$(lsof -ti:$port 2>/dev/null)
    if [ -n "$pids" ]; then
        echo -e "${YELLOW}Port $port busy — stopping existing process...${NC}"
        echo "$pids" | xargs kill 2>/dev/null
        sleep 2
    fi
}

free_port $BACKEND_PORT
free_port $FRONTEND_PORT

# --- cleanup on exit ---
cleanup() {
    echo ""
    echo -e "${CYAN}Stopping servers...${NC}"
    [ -n "$DJANGO_PID" ] && kill $DJANGO_PID 2>/dev/null
    [ -n "$FRONTEND_PID" ] && kill $FRONTEND_PID 2>/dev/null
    wait 2>/dev/null
    echo -e "${GREEN}All stopped.${NC}"
    exit 0
}
trap cleanup INT TERM

# --- start Django backend ---
echo -e "${CYAN}Starting Django backend...${NC}"
cd "$BASE_DIR/backend"
if [ -d "venv" ]; then
    source venv/bin/activate
fi
python manage.py runserver $BACKEND_PORT > "$LOG_DIR/backend.log" 2>&1 &
DJANGO_PID=$!

# --- start frontend ---
echo -e "${CYAN}Starting frontend server...${NC}"
cd "$BASE_DIR/frontend"
python3 -m http.server $FRONTEND_PORT > "$LOG_DIR/frontend.log" 2>&1 &
FRONTEND_PID=$!

# --- wait for backend to be ready ---
echo -e "${CYAN}Waiting for backend to be ready...${NC}"
for i in $(seq 1 20); do
    if curl -s "http://127.0.0.1:$BACKEND_PORT/health" > /dev/null 2>&1; then
        echo -e "${GREEN}Backend ready.${NC}"
        break
    fi
    sleep 1
done

# --- verify both are up ---
BACKEND_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$BACKEND_PORT/health" 2>/dev/null)
FRONTEND_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:$FRONTEND_PORT/storefront/index.html" 2>/dev/null)

echo ""
echo "============================================"
echo -e "  ${GREEN}Smart Hardware is running${NC}"
echo "============================================"
echo ""
echo -e "  Storefront : ${CYAN}http://localhost:$FRONTEND_PORT/storefront/index.html${NC}"
echo -e "  API        : ${CYAN}http://127.0.0.1:$BACKEND_PORT/api/v1/products/${NC}"
echo -e "  Health     : ${CYAN}http://127.0.0.1:$BACKEND_PORT/health${NC}"
echo -e "  Django Admin: ${CYAN}http://127.0.0.1:$BACKEND_PORT/admin/${NC}"
echo "               login: admin / admin123"
echo ""
echo "  Backend  : HTTP $BACKEND_STATUS"
echo "  Frontend : HTTP $FRONTEND_STATUS"
echo ""
echo "  Logs: $LOG_DIR/"
echo "============================================"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop both servers${NC}"
echo ""

wait