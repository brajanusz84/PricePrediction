#!/usr/bin/env python3
"""
Bybit V5 Whale Hunter - Setup Script
===================================
Automated setup and configuration for real Bybit V5 integration

Usage:
    python setup_bybit_v5.py
"""

import os
import sys
import subprocess
import json
from pathlib import Path
from typing import Dict, Optional
import requests

def print_banner():
    """Print setup banner"""
    banner = """
╔══════════════════════════════════════════════════════════════╗
║                🐋 BYBIT V5 WHALE HUNTER SETUP 🐋              ║
║                                                              ║
║  Automated setup for real Bybit V5 API integration          ║
║  ✓ Dependencies installation                                 ║
║  ✓ API key configuration                                     ║
║  ✓ Connection testing                                        ║
║  ✓ Performance optimization                                  ║
╚══════════════════════════════════════════════════════════════╝
    """
    print(banner)

def check_python_version():
    """Check if Python version is compatible"""
    if sys.version_info < (3, 8):
        print("❌ Python 3.8+ required. Current version:", sys.version)
        return False
    
    print(f"✅ Python {sys.version_info.major}.{sys.version_info.minor} detected")
    return True

def install_dependencies():
    """Install required dependencies"""
    print("\n📦 Installing dependencies...")
    
    # Core requirements
    core_packages = [
        "pybit>=5.7.0",
        "requests>=2.31.0", 
        "websockets>=11.0",
        "uvloop>=0.17.0",
        "polars[all]>=0.19.0",
        "orjson>=3.9.0",
        "numba>=0.58.0",
        "numpy>=1.24.0",
        "rich>=13.0.0",
        "psutil>=5.9.0",
        "cryptography>=41.0.0"
    ]
    
    for package in core_packages:
        try:
            print(f"Installing {package}...")
            subprocess.run([sys.executable, "-m", "pip", "install", package], 
                         check=True, capture_output=True)
            print(f"✅ {package.split('>=')[0]} installed")
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to install {package}: {e}")
            return False
    
    return True

def install_performance_packages():
    """Install optional performance packages"""
    print("\n🚀 Installing performance packages...")
    
    performance_packages = [
        "numpy[mkl]",  # Intel MKL for faster math
        "bottleneck",  # Fast aggregations
        "numexpr",     # Fast expressions
        "httpx[http2]" # Better HTTP client
    ]
    
    for package in performance_packages:
        try:
            print(f"Installing {package}...")
            subprocess.run([sys.executable, "-m", "pip", "install", package], 
                         check=True, capture_output=True)
            print(f"✅ {package} installed")
        except subprocess.CalledProcessError:
            print(f"⚠️  {package} installation failed (optional)")
    
    return True

def test_bybit_connection():
    """Test connection to Bybit API"""
    print("\n🔌 Testing Bybit API connection...")
    
    try:
        # Test public endpoints (no API key needed)
        testnet_url = "https://api-testnet.bybit.com/v5/market/time"
        mainnet_url = "https://api.bybit.com/v5/market/time"
        
        # Test testnet
        response = requests.get(testnet_url, timeout=10)
        if response.status_code == 200:
            print("✅ Testnet connection successful")
        else:
            print("❌ Testnet connection failed")
            return False
        
        # Test mainnet
        response = requests.get(mainnet_url, timeout=10)
        if response.status_code == 200:
            print("✅ Mainnet connection successful")
        else:
            print("⚠️  Mainnet connection failed")
        
        # Test market data
        ticker_url = "https://api-testnet.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT"
        response = requests.get(ticker_url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get("retCode") == 0:
                price = data["result"]["list"][0]["lastPrice"]
                print(f"✅ Market data working - BTC Price: ${price}")
            else:
                print("❌ Market data API error")
                return False
        
        return True
        
    except Exception as e:
        print(f"❌ Connection test failed: {e}")
        return False

def create_config_file():
    """Create configuration file"""
    print("\n⚙️  Creating configuration file...")
    
    config = {
        "api": {
            "testnet": True,
            "api_key": "",
            "api_secret": "",
            "recv_window": 5000
        },
        "trading": {
            "symbol": "BTCUSDT",
            "max_position_size": 0.01,
            "risk_per_trade": 0.02,
            "confidence_threshold": 0.6
        },
        "performance": {
            "use_uvloop": True,
            "polars_threads": os.cpu_count(),
            "numba_cache": True,
            "detection_interval": 2.0
        },
        "whale_detection": {
            "imbalance_threshold": 0.3,
            "volume_ratio_threshold": 2.0,
            "large_order_threshold": 3.0,
            "spread_threshold": 0.0005
        }
    }
    
    config_path = Path("config.json")
    with open(config_path, "w") as f:
        json.dump(config, f, indent=4)
    
    print(f"✅ Configuration saved to {config_path}")
    return config_path

def setup_api_keys():
    """Interactive API key setup"""
    print("\n🔑 API Key Setup")
    print("=" * 50)
    print("To use trading features, you need Bybit API keys.")
    print("You can skip this for market data only mode.")
    print()
    
    setup_keys = input("Do you want to configure API keys now? (y/n): ").lower()
    
    if setup_keys != 'y':
        print("⚠️  Skipping API key setup. You can add them to config.json later.")
        return None
    
    print("\n📋 How to get Bybit API keys:")
    print("1. Go to https://www.bybit.com")
    print("2. Register/Login to your account")
    print("3. Go to API Management")
    print("4. Create new API key with permissions:")
    print("   - 'Read' for market data")
    print("   - 'Trade' for placing orders")
    print("5. Copy API Key and Secret")
    print()
    
    api_key = input("Enter your API Key (or press Enter to skip): ").strip()
    if not api_key:
        return None
    
    api_secret = input("Enter your API Secret: ").strip()
    if not api_secret:
        return None
    
    use_testnet = input("Use Testnet? (recommended for testing) (y/n): ").lower() == 'y'
    
    # Update config file
    config_path = Path("config.json")
    if config_path.exists():
        with open(config_path, "r") as f:
            config = json.load(f)
        
        config["api"]["api_key"] = api_key
        config["api"]["api_secret"] = api_secret
        config["api"]["testnet"] = use_testnet
        
        with open(config_path, "w") as f:
            json.dump(config, f, indent=4)
        
        print("✅ API keys saved to config.json")
        return {"api_key": api_key, "api_secret": api_secret, "testnet": use_testnet}
    
    return None

def test_api_authentication(api_config: Optional[Dict]):
    """Test API authentication"""
    if not api_config:
        print("⚠️  Skipping API authentication test (no keys provided)")
        return True
    
    print("\n🔐 Testing API authentication...")
    
    try:
        import hmac
        import hashlib
        import time
        
        api_key = api_config["api_key"]
        api_secret = api_config["api_secret"]
        testnet = api_config["testnet"]
        
        base_url = "https://api-testnet.bybit.com" if testnet else "https://api.bybit.com"
        
        # Test authenticated endpoint
        timestamp = str(int(time.time() * 1000))
        recv_window = "5000"
        params = '{"accountType":"UNIFIED"}'
        
        # Generate signature
        param_str = timestamp + api_key + recv_window + params
        signature = hmac.new(
            api_secret.encode('utf-8'),
            param_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        headers = {
            "X-BAPI-API-KEY": api_key,
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": recv_window,
            "X-BAPI-SIGN": signature,
            "Content-Type": "application/json"
        }
        
        response = requests.get(
            f"{base_url}/v5/account/wallet-balance?accountType=UNIFIED",
            headers=headers,
            timeout=10
        )
        
        if response.status_code == 200:
            data = response.json()
            if data.get("retCode") == 0:
                print("✅ API authentication successful")
                return True
            else:
                print(f"❌ API error: {data.get('retMsg')}")
                return False
        else:
            print(f"❌ API request failed: {response.status_code}")
            return False
            
    except Exception as e:
        print(f"❌ Authentication test failed: {e}")
        return False

def create_run_script():
    """Create convenient run script"""
    print("\n📝 Creating run script...")
    
    run_script = """#!/usr/bin/env python3
import json
import sys
from pathlib import Path

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

# Import the whale hunter
try:
    from whale_hunter_bybit_v5 import RealBybitWhaleHunter, main
    import asyncio
    
    # Load config
    config_path = Path("config.json")
    if config_path.exists():
        with open(config_path) as f:
            config = json.load(f)
        
        print("🐋 Starting Bybit V5 Whale Hunter with config...")
        print(f"Testnet: {config['api']['testnet']}")
        print(f"Symbol: {config['trading']['symbol']}")
        print(f"Confidence threshold: {config['whale_detection']['confidence_threshold']}")
        print()
        
        asyncio.run(main())
    else:
        print("❌ config.json not found. Run setup_bybit_v5.py first")
        
except ImportError as e:
    print(f"❌ Import error: {e}")
    print("Run: pip install -r requirements_bybit_v5.txt")
except Exception as e:
    print(f"❌ Error: {e}")
"""
    
    with open("run_whale_hunter.py", "w") as f:
        f.write(run_script)
    
    # Make executable on Unix systems
    if os.name != 'nt':
        os.chmod("run_whale_hunter.py", 0o755)
    
    print("✅ Run script created: run_whale_hunter.py")

def main():
    """Main setup function"""
    print_banner()
    
    # Check Python version
    if not check_python_version():
        return False
    
    # Install dependencies
    if not install_dependencies():
        print("❌ Dependency installation failed")
        return False
    
    # Install performance packages
    install_performance_packages()
    
    # Test connection
    if not test_bybit_connection():
        print("❌ Connection test failed")
        return False
    
    # Create config
    config_path = create_config_file()
    
    # Setup API keys
    api_config = setup_api_keys()
    
    # Test authentication
    test_api_authentication(api_config)
    
    # Create run script
    create_run_script()
    
    # Final instructions
    print("\n" + "="*60)
    print("🎉 SETUP COMPLETE!")
    print("="*60)
    print()
    print("📁 Files created:")
    print("   ├── config.json          (Configuration)")
    print("   └── run_whale_hunter.py  (Run script)")
    print()
    print("🚀 To start whale hunting:")
    print("   python run_whale_hunter.py")
    print()
    print("📖 Or run directly:")
    print("   python whale_hunter_bybit_v5.py")
    print()
    print("⚙️  To modify settings:")
    print("   Edit config.json")
    print()
    
    if api_config:
        env = "TESTNET" if api_config["testnet"] else "MAINNET"
        print(f"🔑 API Keys configured for: {env}")
    else:
        print("⚠️  No API keys configured - market data only mode")
    
    print("\n🐋 Happy whale hunting! 🐋")
    return True

if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n❌ Setup cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Setup failed: {e}")
        sys.exit(1)