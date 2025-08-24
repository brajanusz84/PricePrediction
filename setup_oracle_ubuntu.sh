#!/bin/bash

# ==============================================================================
# ORACLE CLOUD UBUNTU WHALE HUNTER - AUTOMATED SETUP
# ==============================================================================
# This script sets up the complete trading environment on Oracle Cloud Ubuntu

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Logging function
log() {
    echo -e "${GREEN}[$(date +'%Y-%m-%d %H:%M:%S')] $1${NC}"
}

warn() {
    echo -e "${YELLOW}[WARNING] $1${NC}"
}

error() {
    echo -e "${RED}[ERROR] $1${NC}"
    exit 1
}

# Banner
echo -e "${BLUE}"
cat << "EOF"
╔══════════════════════════════════════════════════════════════╗
║           🐋 ORACLE CLOUD UBUNTU WHALE HUNTER 🐋              ║
║                    AUTOMATED SETUP                          ║
║                                                              ║
║  Complete trading bot with .env config & Telegram interface ║
╚══════════════════════════════════════════════════════════════╝
EOF
echo -e "${NC}"

# Check if running as root
if [[ $EUID -eq 0 ]]; then
   error "This script should not be run as root. Use a regular user with sudo privileges."
fi

# Check Ubuntu version
if ! lsb_release -d | grep -q "Ubuntu"; then
    error "This script is designed for Ubuntu. Detected: $(lsb_release -d)"
fi

log "Starting Oracle Cloud Ubuntu setup..."

# ==============================================================================
# SYSTEM UPDATE AND DEPENDENCIES
# ==============================================================================

log "Updating system packages..."
sudo apt update && sudo apt upgrade -y

log "Installing system dependencies..."
sudo apt install -y \
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    build-essential \
    git \
    curl \
    wget \
    htop \
    nano \
    vim \
    screen \
    tmux \
    ufw \
    fail2ban \
    unzip

# ==============================================================================
# PYTHON ENVIRONMENT SETUP
# ==============================================================================

log "Setting up Python environment..."

# Create project directory
PROJECT_DIR="$HOME/whale-hunter"
mkdir -p "$PROJECT_DIR"
cd "$PROJECT_DIR"

# Create virtual environment
log "Creating Python virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Upgrade pip
log "Upgrading pip..."
pip install --upgrade pip setuptools wheel

# Install Python dependencies
log "Installing Python dependencies..."
pip install -r requirements_oracle.txt || {
    warn "requirements_oracle.txt not found. Installing core dependencies..."
    pip install \
        pybit>=5.7.0 \
        requests>=2.31.0 \
        python-telegram-bot>=20.7 \
        uvloop>=0.17.0 \
        "polars[all]>=0.19.0" \
        orjson>=3.9.0 \
        numba>=0.58.0 \
        numpy>=1.24.0 \
        bottleneck>=1.3.7 \
        numexpr>=2.8.7 \
        python-dotenv>=1.0.0 \
        pydantic>=2.0.0 \
        rich>=13.0.0 \
        psutil>=5.9.0 \
        cryptography>=41.0.0 \
        websockets>=11.0
}

# ==============================================================================
# FIREWALL CONFIGURATION
# ==============================================================================

log "Configuring UFW firewall..."
sudo ufw --force reset
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow ssh
sudo ufw allow 22
sudo ufw --force enable

log "Firewall status:"
sudo ufw status verbose

# ==============================================================================
# SECURITY HARDENING
# ==============================================================================

log "Applying security hardening..."

# Configure fail2ban
sudo systemctl enable fail2ban
sudo systemctl start fail2ban

# Create whale hunter user (if not exists)
if ! id "whalerunner" &>/dev/null; then
    log "Creating whale hunter user..."
    sudo useradd -m -s /bin/bash whalerunner
    sudo usermod -aG sudo whalerunner
fi

# Set proper permissions
sudo chown -R $USER:$USER "$PROJECT_DIR"
chmod 755 "$PROJECT_DIR"

# ==============================================================================
# CONFIGURATION FILES
# ==============================================================================

log "Setting up configuration files..."

# Copy .env.example to .env if it doesn't exist
if [[ ! -f .env ]]; then
    if [[ -f .env.example ]]; then
        cp .env.example .env
        log "Created .env file from .env.example"
        warn "Please edit .env file with your API keys and settings!"
    else
        log "Creating basic .env file..."
        cat > .env << 'EOF'
# Basic configuration - EDIT THESE VALUES!
BYBIT_API_KEY=your_api_key_here
BYBIT_API_SECRET=your_api_secret_here
BYBIT_TESTNET=true

TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here
ADMIN_USER_IDS=123456789

TRADING_PAIRS=BTCUSDT,ETHUSDT,SOLUSDT
LEVERAGE=10
MAX_POSITION_SIZE=100.0
RISK_PER_TRADE=0.02

WHALE_CONFIDENCE_THRESHOLD=0.75
MIN_WHALE_VOLUME=50000.0

MAX_MEMORY_MB=1024
CPU_CORES=2
ANALYSIS_INTERVAL=2.0

ENABLE_TELEGRAM_ALERTS=true
LOG_LEVEL=INFO
EOF
        warn "Created basic .env file. Please edit it with your settings!"
    fi
fi

# Make .env file secure
chmod 600 .env

# ==============================================================================
# SYSTEMD SERVICE SETUP
# ==============================================================================

log "Setting up systemd service..."

# Create systemd service file
sudo tee /etc/systemd/system/whale-hunter.service > /dev/null << EOF
[Unit]
Description=Whale Hunter Trading Bot
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
Group=$USER
WorkingDirectory=$PROJECT_DIR
Environment=PATH=$PROJECT_DIR/venv/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=$PROJECT_DIR/venv/bin/python whale_hunter_oracle_ubuntu.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=whale-hunter

# Security settings
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$PROJECT_DIR

[Install]
WantedBy=multi-user.target
EOF

# Reload systemd and enable service
sudo systemctl daemon-reload
sudo systemctl enable whale-hunter

# ==============================================================================
# LOG ROTATION SETUP
# ==============================================================================

log "Setting up log rotation..."

sudo tee /etc/logrotate.d/whale-hunter > /dev/null << EOF
$PROJECT_DIR/whale_hunter.log {
    daily
    missingok
    rotate 7
    compress
    delaycompress
    notifempty
    copytruncate
    su $USER $USER
}
EOF

# ==============================================================================
# BACKUP DIRECTORY
# ==============================================================================

log "Creating backup directory..."
mkdir -p "$PROJECT_DIR/backups"
mkdir -p "$PROJECT_DIR/logs"

# ==============================================================================
# ORACLE CLOUD SPECIFIC OPTIMIZATIONS
# ==============================================================================

log "Applying Oracle Cloud optimizations..."

# Check if we're on Oracle Cloud
if curl -s --connect-timeout 5 http://169.254.169.254/opc/v1/instance/ > /dev/null 2>&1; then
    log "Oracle Cloud detected. Applying specific optimizations..."
    
    # Get instance information
    INSTANCE_INFO=$(curl -s http://169.254.169.254/opc/v1/instance/)
    log "Instance metadata retrieved"
    
    # Optimize for Oracle Cloud ARM instances if detected
    if echo "$INSTANCE_INFO" | grep -q "aarch64"; then
        log "ARM64 instance detected. Applying ARM optimizations..."
        export OPENBLAS_NUM_THREADS=1
        export MKL_NUM_THREADS=1
    fi
    
    # Set appropriate memory settings based on instance shape
    MEMORY_GB=$(free -g | awk '/^Mem:/{print $2}')
    if [[ $MEMORY_GB -le 1 ]]; then
        log "Low memory instance detected (${MEMORY_GB}GB). Applying conservative settings..."
        sed -i 's/MAX_MEMORY_MB=1024/MAX_MEMORY_MB=512/' .env
        sed -i 's/CPU_CORES=2/CPU_CORES=1/' .env
        sed -i 's/ANALYSIS_INTERVAL=2.0/ANALYSIS_INTERVAL=5.0/' .env
    fi
else
    log "Oracle Cloud not detected. Skipping cloud-specific optimizations."
fi

# ==============================================================================
# MONITORING SETUP
# ==============================================================================

log "Setting up monitoring scripts..."

# Create monitoring script
cat > monitor.sh << 'EOF'
#!/bin/bash

# Whale Hunter Monitoring Script
echo "🐋 WHALE HUNTER MONITORING"
echo "=========================="
echo

echo "📊 System Status:"
echo "CPU Usage: $(top -bn1 | grep "Cpu(s)" | awk '{print $2}' | cut -d'%' -f1)%"
echo "Memory Usage: $(free | grep Mem | awk '{printf("%.1f%%"), $3/$2 * 100.0}')"
echo "Disk Usage: $(df -h / | awk 'NR==2{printf "%s", $5}')"
echo

echo "🔧 Service Status:"
sudo systemctl is-active whale-hunter
echo

echo "📈 Recent Logs (last 10 lines):"
sudo journalctl -u whale-hunter -n 10 --no-pager
echo

echo "💰 Process Info:"
ps aux | grep whale_hunter_oracle_ubuntu.py | grep -v grep || echo "Process not running"
EOF

chmod +x monitor.sh

# Create quick start script
cat > start.sh << 'EOF'
#!/bin/bash

echo "🚀 Starting Whale Hunter..."

# Activate virtual environment
source venv/bin/activate

# Check .env file
if [[ ! -f .env ]]; then
    echo "❌ .env file not found! Please create it first."
    exit 1
fi

# Check if running as service
if sudo systemctl is-active --quiet whale-hunter; then
    echo "⚠️  Service is already running. Stop it first with: sudo systemctl stop whale-hunter"
    exit 1
fi

# Start in foreground for testing
echo "Starting in foreground mode (Ctrl+C to stop)..."
python whale_hunter_oracle_ubuntu.py
EOF

chmod +x start.sh

# Create stop script
cat > stop.sh << 'EOF'
#!/bin/bash

echo "🛑 Stopping Whale Hunter..."
sudo systemctl stop whale-hunter
echo "Whale Hunter stopped."
EOF

chmod +x stop.sh

# ==============================================================================
# FINAL SETUP AND TESTING
# ==============================================================================

log "Running final checks..."

# Check Python environment
log "Python version: $(python --version)"
log "Pip packages installed: $(pip list | wc -l)"

# Check system resources
log "System information:"
echo "  CPU Cores: $(nproc)"
echo "  Memory: $(free -h | grep '^Mem:' | awk '{print $2}')"
echo "  Disk Space: $(df -h / | awk 'NR==2{print $4}' | head -1) available"

# Check network connectivity
log "Testing network connectivity..."
if curl -s --connect-timeout 5 https://api.bybit.com/v5/market/time > /dev/null; then
    log "✓ Bybit API connectivity: OK"
else
    warn "✗ Bybit API connectivity: FAILED"
fi

if curl -s --connect-timeout 5 https://api.telegram.org > /dev/null; then
    log "✓ Telegram API connectivity: OK"
else
    warn "✗ Telegram API connectivity: FAILED"
fi

# ==============================================================================
# COMPLETION MESSAGE
# ==============================================================================

echo
echo -e "${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║                    🎉 SETUP COMPLETE! 🎉                      ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo

log "Oracle Cloud Ubuntu Whale Hunter setup completed successfully!"
echo
echo -e "${YELLOW}📋 NEXT STEPS:${NC}"
echo "1. Edit the .env file with your API keys:"
echo "   nano .env"
echo
echo "2. Test the configuration:"
echo "   ./start.sh"
echo
echo "3. Start as a service:"
echo "   sudo systemctl start whale-hunter"
echo
echo "4. Monitor the service:"
echo "   ./monitor.sh"
echo
echo -e "${YELLOW}📁 Important Files:${NC}"
echo "• Configuration: .env"
echo "• Main script: whale_hunter_oracle_ubuntu.py"
echo "• Service file: /etc/systemd/system/whale-hunter.service"
echo "• Logs: sudo journalctl -u whale-hunter -f"
echo
echo -e "${YELLOW}🔧 Useful Commands:${NC}"
echo "• Start service: sudo systemctl start whale-hunter"
echo "• Stop service: sudo systemctl stop whale-hunter"
echo "• Restart service: sudo systemctl restart whale-hunter"
echo "• Check status: sudo systemctl status whale-hunter"
echo "• View logs: sudo journalctl -u whale-hunter -f"
echo "• Monitor system: ./monitor.sh"
echo
echo -e "${YELLOW}🛡️  Security Notes:${NC}"
echo "• Firewall is enabled and configured"
echo "• fail2ban is active"
echo "• .env file permissions are restricted"
echo "• Service runs with limited privileges"
echo
echo -e "${YELLOW}⚠️  IMPORTANT:${NC}"
echo "• ALWAYS start with BYBIT_TESTNET=true"
echo "• Test with small amounts first"
echo "• Monitor system resources"
echo "• Keep API keys secure"
echo "• Regular backups recommended"
echo
log "Setup script completed. Happy whale hunting! 🐋"