#!/bin/bash

# BookVe Security Setup Script

set -e

echo "🔒 Setting up security configurations..."

# Install fail2ban
sudo yum install -y fail2ban

# Configure fail2ban for BookVe
sudo tee /etc/fail2ban/jail.local > /dev/null << 'EOF'
[DEFAULT]
bantime = 3600
findtime = 600
maxretry = 5

[sshd]
enabled = true

[nginx-limit-req]
enabled = true
filter = nginx-limit-req
logpath = /var/log/nginx/error.log
maxretry = 10

[nginx-noscript]
enabled = true
filter = nginx-noscript
logpath = /var/log/nginx/access.log
maxretry = 3

[nginx-badbots]
enabled = true
filter = nginx-badbots
logpath = /var/log/nginx/access.log
maxretry = 2

[nginx-noproxy]
enabled = true
filter = nginx-noproxy
logpath = /var/log/nginx/access.log
maxretry = 2
EOF

# Start and enable fail2ban
sudo systemctl start fail2ban
sudo systemctl enable fail2ban

# Configure firewall
echo "Configuring firewall..."
sudo yum install -y firewalld
sudo systemctl start firewalld
sudo systemctl enable firewalld

# Allow necessary ports
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --permanent --add-port=22/tcp
sudo firewall-cmd --reload

# Set up SELinux contexts (if SELinux is enabled)
if getenforce | grep -q "Enforcing"; then
    echo "Configuring SELinux..."
    sudo setsebool -P httpd_can_network_connect 1
    sudo setsebool -P httpd_can_network_relay 1
fi

# Create security audit script
cat > /home/ec2-user/bookve/scripts/security_audit.sh << 'EOF'
#!/bin/bash

echo "🔍 Running BookVe Security Audit..."
echo "Date: $(date)"
echo "================================"

# Check for exposed ports
echo -e "\n📡 Exposed Ports:"
sudo netstat -tlnp | grep LISTEN

# Check for failed login attempts
echo -e "\n🚫 Failed SSH Login Attempts (last 24h):"
sudo grep "Failed password" /var/log/secure | tail -20

# Check fail2ban status
echo -e "\n🛡️ Fail2ban Status:"
sudo fail2ban-client status
sudo fail2ban-client status sshd

# Check Docker container security
echo -e "\n🐳 Docker Security:"
docker ps --format "table {{.Names}}\t{{.Image}}\t{{.Status}}"

# Check for security updates
echo -e "\n📦 Available Security Updates:"
sudo yum check-update --security

# Check SSL certificate expiry
echo -e "\n🔐 SSL Certificate Status:"
openssl x509 -enddate -noout -in /home/ec2-user/bookve/nginx/ssl/cert.pem

echo -e "\n✅ Security audit completed"
EOF

chmod +x /home/ec2-user/bookve/scripts/security_audit.sh

# Set up automatic security updates
sudo yum install -y yum-cron
sudo sed -i 's/apply_updates = no/apply_updates = yes/' /etc/yum/yum-cron.conf
sudo systemctl enable yum-cron
sudo systemctl start yum-cron

echo "✅ Security setup completed!" 