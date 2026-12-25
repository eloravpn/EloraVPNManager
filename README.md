# Elora VPN Manager

> A comprehensive VPN management solution with multi-zone support, automated account management, and real-time monitoring.

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**[Install Elora](docs/deployment/install.md)** · [Update and roll back](docs/deployment/update-and-roll-back.md) · [Backups](docs/deployment/backups.md) · [Development](docs/development.md)

> **Coming from `install.sh`?** Do not do a fresh install: it starts with an empty database. [Move your server into Docker](docs/deployment/migrate-to-docker.md) ([فارسی](docs/deployment/migrate-to-docker.fa.md)) with all its data.

## 📝 Tutorial Video

<div align="center">

<a href="https://t.me/EloraVPNManager/14">
  <img src="https://raw.githubusercontent.com/maurodesouza/profile-readme-generator/master/src/assets/icons/social/youtube/default.svg" width="52" height="40" alt="youtube logo"/>
</a>

</div>

## 📚 Help / راهنما

| | English | فارسی |
|---|---|---|
| Operators | [Tour of the panel](docs/help/en/operators/getting-started/tour-of-the-panel.md) | [آشنایی با پنل](docs/help/fa/operators/getting-started/tour-of-the-panel.md) |
| Customers | [Get started](docs/help/en/customers/get-started.md) | [شروع کار](docs/help/fa/customers/get-started.md) |

[All pages](docs/help/README.md). The panel shows the same pages at `/help` for operators and `/guide` for customers.

## 🚀 Features

### 🌍 Multi-Zone Management
- Distributed server management across multiple zones
- Automatic configuration synchronization
- Load balancing and failover support
- Centralized control panel

### 👥 Account Management
- Automated account creation and deployment
- Shopping system integration
- Traffic monitoring and usage tracking
- Flexible subscription management

### 🔄 Integration
- X-UI panel synchronization
- Telegram bot interface
- Subscription URL system
- Multiple client support

## 📋 System Overview

The system manages VPN services through three main components:

```mermaid
graph TB
    %% Main Components
    CP((Control<br>Panel))
    
    %% Zones with rounded rectangles
    subgraph "Zones"
        Z1[Zone A - Europe]
        Z2[Zone B - Asia]
    end

    %% Servers as circles
    S1((Server<br>Germany))
    S2((Server<br>France))
    S3((Server<br>Singapore))

    %% User Access as hexagons
    U1{VPN Client}
    U2{Telegram Bot}

    %% Simple Connections
    CP --> Z1 & Z2
    Z1 --> S1 & S2
    Z2 --> S3
    U1 & U2 --> CP

    %% Clean Modern Colors
    classDef panel fill:#6366F1,stroke:#4338CA,stroke-width:2px,color:#fff
    classDef zone fill:#34D399,stroke:#059669,stroke-width:2px,color:#fff
    classDef server fill:#F472B6,stroke:#DB2777,stroke-width:2px,color:#fff
    classDef user fill:#60A5FA,stroke:#2563EB,stroke-width:2px,color:#fff

    class CP panel
    class Z1,Z2 zone
    class S1,S2,S3 server
    class U1,U2 user

    %% Add Labels
    linkStyle default stroke:#6B7280,stroke-width:2px
```

### Core Functions
- Account creation and management
- Traffic monitoring and control
- Server synchronization
- User access management

## 🛠️ Setup Requirements

### Server Side
- SSL certificate
- Domain configuration
- X-UI panel installation
- Database system

### Client Side
- X-ray compatible client
- Telegram account (for bot access)
- Valid subscription URL

## 📱 Access Methods

### 1. Subscription URL
- One-click configuration
- Automatic updates
- Multiple client support

### 2. Telegram Bot
- Account management
- Usage monitoring
- Support access
- Instant notifications

### 3. VPN Clients
- Cross-platform support
- Auto-configuration
- Server selection

## ⚙️ How It Works

1. **Account Creation**
   - Manual or automatic creation
   - Zone assignment
   - Server configuration

2. **Server Sync**
   - Configuration deployment
   - Traffic monitoring
   - Status updates

3. **User Access**
   - Subscription URL generation
   - Client configuration
   - Usage tracking

## 📊 Monitoring Features

- Real-time traffic statistics
- Server status monitoring
- User activity tracking
- System health checks

## 🔐 Security Features

- SSL encryption
- Domain validation
- Access control
- Traffic encryption
- Secure protocols

## ✨ Key Benefits

### For Users
- Easy account management
- Multiple access methods
- Real-time monitoring
- Automatic configuration

### For Administrators
- Centralized management
- Automated operations
- Comprehensive monitoring
- Revenue tracking


## 📦 Installation

Elora, its database and the web server run in Docker. You need a server with Debian 12 or Ubuntu 22.04 or newer (`amd64`), 2 GB of memory, 10 GB of free disk space, and a domain.

| To | Read |
|---|---|
| Install on a new server | [Install Elora](docs/deployment/install.md) |
| Update, or return to the version before | [Update and roll back](docs/deployment/update-and-roll-back.md) |
| Back up and restore | [Backups](docs/deployment/backups.md) |
| Move a server that was installed with `install.sh` | [Move an old server into Docker](docs/deployment/migrate-to-docker.md) ([فارسی](docs/deployment/migrate-to-docker.fa.md)) |

HTTPS certificates are requested and renewed automatically. The installation prints the panel's address, the user `admin` and a random password.

Most settings are in the panel, under Settings. The others are in `/opt/elora/.env`; after a change, run `sudo docker restart elora-elora-1`.

### Admins

`SUDO_USERNAME` and `SUDO_PASSWORD` in that file only create the first owner, at the first start. After that, change your password under **My profile** and add more people on the **Admins** page. If no owner can sign in, run `sudo elora reset-owner <username>`. More: [Manage admins](docs/help/en/operators/how-to/manage-admins.md).

## 📖 Usage Guidelines

### Administrator Tasks
1. Check that the panel opens with HTTPS
2. Set up zones and servers
3. Monitor system health
4. Manage user accounts

### User Tasks
1. Purchase/activate account
2. Get subscription URL
3. Configure VPN client
4. Monitor usage via bot

## 🛠 Troubleshooting

```bash
sudo elora status                # version and health
sudo elora logs                  # the last messages
sudo elora logs --follow elora   # follow Elora's messages
sudo elora logs caddy            # HTTPS and certificates
```

What happened during the last update or restore is in `/opt/elora/last-run.log`.

Still stuck? [Open an issue](https://github.com/NaderJafari/EloraVPNManager/issues) with the output of `sudo elora status` and the messages around the problem. Everyone can read issues: remove passwords, tokens, domains and customer data first.

## 🧑‍💻 Repository Layout

The backend and the web panel live in this one repository:

- `src/`, `tests/`: Python backend (FastAPI)
- `panel/`: React web panel (formerly `eloravpn/EloraVPNManagerPanel`, imported with its history)
- `docker/`, `deploy/`: the image and the files of a server

Each release is one Docker image with the backend and the panel from the same commit.

Run the panel locally with `cd panel && yarn install && yarn start` (it expects the backend on `http://localhost:8000`).

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🤝 Support

For support, please:
- Join our Telegram channel
- Check documentation
- Submit issues via GitHub



### Contact US in Telegram
[Elora VPN](https://t.me/eloravpn)

---

_Made with ❤️ for better VPN management_
