#!/bin/bash

# BookVe AWS EC2 Deployment Script

set -e

echo "🚀 Starting BookVe deployment..."

# Configuration
REPO_URL="https://github.com/yourusername/bookve.git"
APP_DIR="/home/ec2-user/bookve"
BRANCH="main"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${GREEN}[$(date +'%Y-%m-%d %H:%M:%S')]${NC} $1"
}

print_error() {
    echo -e "${RED}[$(date +'%Y-%m-%d %H:%M:%S')] ERROR:${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[$(date +'%Y-%m-%d %H:%M:%S')] WARNING:${NC} $1"
}

# Update system packages
print_status "Updating system packages..."
sudo yum update -y

# Install Docker if not present
if ! command -v docker &> /dev/null; then
    print_status "Installing Docker..."
    sudo yum install -y docker
    sudo service docker start
    sudo usermod -a -G docker ec2-user
    print_status "Docker installed successfully"
else
    print_status "Docker already installed"
fi

# Install Docker Compose if not present
if ! command -v docker-compose &> /dev/null; then
    print_status "Installing Docker Compose..."
    sudo curl -L "https://github.com/docker/compose/releases/download/v2.20.0/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
    sudo chmod +x /usr/local/bin/docker-compose
    print_status "Docker Compose installed successfully"
else
    print_status "Docker Compose already installed"
fi

# Install Git if not present
if ! command -v git &> /dev/null; then
    print_status "Installing Git..."
    sudo yum install -y git
else
    print_status "Git already installed"
fi

# Clone or update repository
if [ -d "$APP_DIR" ]; then
    print_status "Updating existing repository..."
    cd $APP_DIR
    git fetch origin
    git reset --hard origin/$BRANCH
    git pull origin $BRANCH
else
    print_status "Cloning repository..."
    git clone -b $BRANCH $REPO_URL $APP_DIR
    cd $APP_DIR
fi

# Create .env file if it doesn't exist
if [ ! -f .env ]; then
    print_warning ".env file not found. Creating from template..."
    cat > .env << EOF
# MongoDB Configuration
MONGODB_URL=your_mongodb_url_here

# API Keys
GOOGLE_BOOKS_API_KEY=your_google_books_api_key_here
WEBNOVEL_API_URL=https://your-webnovel-api-url.com

# Frontend Configuration
REACT_APP_API_URL=http://localhost:8000
EOF
    print_warning "Please update .env file with your actual configuration values"
    exit 1
fi

# Stop existing containers
print_status "Stopping existing containers..."
docker-compose -f docker-compose.prod.yml down

# Remove old images to save space
print_status "Cleaning up old Docker images..."
docker image prune -f

# Build and start containers
print_status "Building and starting containers..."
docker-compose -f docker-compose.prod.yml up -d --build

# Wait for services to be healthy
print_status "Waiting for services to be healthy..."
sleep 10

# Check container status
print_status "Checking container status..."
docker-compose -f docker-compose.prod.yml ps

# Setup SSL certificates (Let's Encrypt)
if [ ! -d "./nginx/ssl" ]; then
    print_status "Setting up SSL certificates..."
    mkdir -p ./nginx/ssl
    # Note: In production, use Let's Encrypt certbot
    # For now, creating self-signed certificates
    openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout ./nginx/ssl/key.pem \
        -out ./nginx/ssl/cert.pem \
        -subj "/C=US/ST=State/L=City/O=BookVe/CN=bookve.com"
fi

# Setup log rotation
print_status "Setting up log rotation..."
sudo tee /etc/logrotate.d/bookve > /dev/null << EOF
$APP_DIR/logs/*.log {
    daily
    missingok
    rotate 14
    compress
    notifempty
    create 0640 ec2-user ec2-user
    sharedscripts
    postrotate
        docker-compose -f $APP_DIR/docker-compose.prod.yml kill -s USR1 nginx
    endscript
}
EOF

# Setup systemd service for auto-start
print_status "Setting up systemd service..."
sudo tee /etc/systemd/system/bookve.service > /dev/null << EOF
[Unit]
Description=BookVe Application
Requires=docker.service
After=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$APP_DIR
ExecStart=/usr/local/bin/docker-compose -f docker-compose.prod.yml up -d
ExecStop=/usr/local/bin/docker-compose -f docker-compose.prod.yml down
User=ec2-user
Group=ec2-user

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable bookve.service

print_status "Deployment completed successfully! 🎉"
print_status "Application should be available at http://$(curl -s http://169.254.169.254/latest/meta-data/public-ipv4)"

# Display container logs
print_status "Recent container logs:"
docker-compose -f docker-compose.prod.yml logs --tail=20 