#!/bin/bash

# LEGENDARY TRADING BOT - ONE COMMAND DEPLOYMENT
# Oracle Cloud Ubuntu Optimized
# Run: chmod +x deploy.sh && ./deploy.sh

set -e

echo "🚀 LEGENDARY TRADING BOT DEPLOYMENT STARTING..."
echo "=================================================="

# Check if running on Oracle Cloud
if [ -f "/etc/oracle-cloud-agent" ]; then
    echo "✅ Oracle Cloud detected - optimizing deployment..."
else
    echo "⚠️  Not running on Oracle Cloud - some optimizations may not apply"
fi

# Update system
echo "📦 Updating system packages..."
sudo apt-get update -y
sudo apt-get upgrade -y

# Install Python and dependencies
echo "🐍 Installing Python and dependencies..."
sudo apt-get install -y python3 python3-pip python3-venv git curl

# Create virtual environment
echo "🔧 Setting up Python virtual environment..."
python3 -m venv legendary_bot_env
source legendary_bot_env/bin/activate

# Install Python packages
echo "📚 Installing Python packages..."
pip install --upgrade pip
pip install -r requirements.txt

# Create bot directory
echo "📁 Setting up bot directory..."
mkdir -p ~/legendary_bot
cp legendary_trading_bot.py ~/legendary_bot/
cp requirements.txt ~/legendary_bot/

# Create systemd service for auto-restart
echo "⚙️  Creating systemd service..."
sudo tee /etc/systemd/system/legendary-bot.service > /dev/null <<EOF
[Unit]
Description=Legendary Trading Bot
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$HOME/legendary_bot
Environment=PATH=$HOME/legendary_bot_env/bin
ExecStart=$HOME/legendary_bot_env/bin/python legendary_trading_bot.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

# Reload systemd and enable service
sudo systemctl daemon-reload
sudo systemctl enable legendary-bot

# Create environment file template
echo "🔐 Creating environment configuration..."
cat > ~/legendary_bot/.env.template <<EOF
# LEGENDARY BOT CONFIGURATION
# Copy this to .env and fill in your values

# Telegram Configuration
TELEGRAM_TOKEN=your_telegram_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here

# Exchange API (optional for demo)
API_KEY=your_api_key_here
API_SECRET=your_api_secret_here

# Trading Configuration
TRADING_MODE=paper  # paper, live, backtest
MAX_POSITION_SIZE=1000
RISK_PER_TRADE=0.02
EOF

# Create startup script
echo "📜 Creating startup script..."
cat > ~/legendary_bot/start.sh <<'EOF'
#!/bin/bash
cd "$(dirname "$0")"
source ../legendary_bot_env/bin/activate

echo "🚀 Starting LEGENDARY TRADING BOT..."
echo "======================================"
echo "Bot will start in 5 seconds..."
echo "Press Ctrl+C to stop"
sleep 5

python legendary_trading_bot.py
EOF

chmod +x ~/legendary_bot/start.sh

# Create stop script
echo "🛑 Creating stop script..."
cat > ~/legendary_bot/stop.sh <<'EOF'
#!/bin/bash
echo "🛑 Stopping LEGENDARY TRADING BOT..."
sudo systemctl stop legendary-bot
echo "✅ Bot stopped"
EOF

chmod +x ~/legendary_bot/stop.sh

# Create status script
echo "📊 Creating status script..."
cat > ~/legendary_bot/status.sh <<'EOF'
#!/bin/bash
echo "📊 LEGENDARY BOT STATUS"
echo "========================"
sudo systemctl status legendary-bot --no-pager -l
echo ""
echo "📈 Recent logs:"
sudo journalctl -u legendary-bot -n 20 --no-pager
EOF

chmod +x ~/legendary_bot/status.sh

# Create logs script
echo "📝 Creating logs script..."
cat > ~/legendary_bot/logs.sh <<'EOF'
#!/bin/bash
echo "📝 LEGENDARY BOT LOGS"
echo "======================"
echo "System logs:"
sudo journalctl -u legendary-bot -f
EOF

chmod +x ~/legendary_bot/logs.sh

# Set permissions
echo "🔒 Setting proper permissions..."
chmod 755 ~/legendary_bot
chmod 644 ~/legendary_bot/*.py
chmod 644 ~/legendary_bot/*.txt

# Create README
echo "📖 Creating documentation..."
cat > ~/legendary_bot/README.md <<'EOF'
# 🚀 LEGENDARY TRADING BOT

## Quick Start
```bash
# Start bot
./start.sh

# Stop bot
./stop.sh

# Check status
./status.sh

# View logs
./logs.sh
```

## Configuration
1. Copy `.env.template` to `.env`
2. Fill in your Telegram bot token and chat ID
3. Configure trading parameters as needed

## Telegram Commands
- `/stop` - Emergency stop
- `/status` - Bot status
- `/pnl` - PnL status
- `/risk` - Risk status
- `/clear_logs` - Clear logs
- `/restart` - Restart bot

## Features
- ✅ Volume Profile Divergence (90s technique)
- ✅ Time & Sales Momentum (2001 technique)
- ✅ Floor Trader Pivot (1995 technique)
- ✅ Anti-liquidation system
- ✅ Telegram emergency controls
- ✅ Oracle Cloud optimized

## Safety Features
- 🛡️ Never go bankrupt
- 🚨 Emergency stop system
- 📊 Real-time monitoring
- 🔄 Auto-restart on failure
EOF

echo ""
echo "🎉 LEGENDARY TRADING BOT DEPLOYMENT COMPLETE!"
echo "=============================================="
echo ""
echo "📁 Bot installed in: ~/legendary_bot"
echo "🚀 To start: cd ~/legendary_bot && ./start.sh"
echo "🛑 To stop: cd ~/legendary_bot && ./stop.sh"
echo "📊 To check status: cd ~/legendary_bot && ./status.sh"
echo ""
echo "🔐 Next steps:"
echo "1. cd ~/legendary_bot"
echo "2. cp .env.template .env"
echo "3. Edit .env with your Telegram bot details"
echo "4. ./start.sh"
echo ""
echo "📱 Telegram bot setup:"
echo "- Message @BotFather on Telegram"
echo "- Create new bot with /newbot"
echo "- Get token and add to .env"
echo "- Start chat with your bot"
echo "- Get chat ID and add to .env"
echo ""
echo "🌟 Your legendary trading bot is ready to dominate the markets!"