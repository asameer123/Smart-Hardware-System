#!/bin/bash
# Stop any running Smart Hardware servers
echo "Stopping servers..."

lsof -ti:8000 2>/dev/null | xargs kill 2>/dev/null && echo "  Backend  (8000) stopped" || echo "  Backend  (8000) not running"
lsof -ti:8080 2>/dev/null | xargs kill 2>/dev/null && echo "  Frontend (8080) stopped" || echo "  Frontend (8080) not running"