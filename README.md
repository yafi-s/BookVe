# BookVe - Book Tracking Application

[![Deploy BookVe](https://github.com/yourusername/bookve/actions/workflows/deploy.yml/badge.svg)](https://github.com/yourusername/bookve/actions/workflows/deploy.yml)

BookVe is a full-stack web application designed for readers to log and track their reading progress without the friction of user accounts. Built with FastAPI, React, and MongoDB.

## 🚀 Features

- **Session-based tracking** - No account required
- **Google Books & WebNovel integration** - Search and add books easily
- **Progress tracking** - Visual progress bars with animations
- **Note-taking** - Add notes to your books
- **AI recommendations** - Get personalized book recommendations
- **Beautiful UI** - Dark theme with red accents and smooth animations

## 🛠️ Tech Stack

- **Backend**: Python 3.11, FastAPI, Motor (async MongoDB)
- **Frontend**: React 18, React Spring, Framer Motion
- **Database**: MongoDB Atlas
- **Deployment**: Docker, AWS EC2, Nginx

## 📋 Prerequisites

- Docker and Docker Compose
- MongoDB Atlas account
- Google Books API key
- Node.js 18+ (for local development)
- Python 3.11+ (for local development)

## 🚀 Quick Start

1. Clone the repository:
```bash
git clone https://github.com/yourusername/bookve.git
cd bookve
```

2. Copy environment variables:
```bash
cp env.example .env
# Edit .env with your configuration
```

3. Start with Docker Compose:
```bash
docker-compose up -d
```

4. Access the application:
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Documentation: http://localhost:8000/docs

## 🏗️ Development Setup

### Backend
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm start
```

## 📦 Deployment

### AWS EC2 Deployment

1. Launch an EC2 instance (Amazon Linux 2)
2. Configure security groups (ports 80, 443, 22)
3. Set up GitHub repository secrets:
   - `AWS_ACCESS_KEY_ID`
   - `AWS_SECRET_ACCESS_KEY`
   - `EC2_HOST`
   - `EC2_SSH_PRIVATE_KEY`

4. Push to main branch to trigger deployment

### Manual Deployment

1. SSH into your EC2 instance
2. Clone the repository
3. Run the deployment script:
```bash
chmod +x deploy.sh
./deploy.sh
```

## 🔧 Configuration

### Environment Variables

Create a `.env` file with the following variables:

```env
# MongoDB Configuration
MONGODB_URL=mongodb+srv://username:password@cluster.mongodb.net/bookve

# API Keys
GOOGLE_BOOKS_API_KEY=your_google_books_api_key


# Frontend Configuration
REACT_APP_API_URL=http://localhost:8000
```

### SSL Certificates

For production, replace self-signed certificates with Let's Encrypt:

```bash
sudo certbot --nginx -d bookve.com -d www.bookve.com
```

## 📊 Monitoring

### Health Checks
- Automated health checks every 5 minutes
- Email alerts for service failures
- Performance monitoring with metrics collection

### Logs
- Application logs: `/var/log/bookve/`
- Nginx logs: `/var/log/nginx/`
- Docker logs: `docker-compose logs`

### Backup
- Daily MongoDB backups to S3
- 7-day retention policy
- Automated cleanup of old backups

## 🔒 Security

### Security Features
- Fail2ban for intrusion prevention
- Rate limiting on API endpoints
- Security headers (HSTS, XSS protection)
- Automatic security updates
- Firewall configuration

### Security Audit
Run the security audit script:
```bash
./scripts/security_audit.sh
```

## 🧪 Testing

### Backend Tests
```bash
cd backend
pytest tests/ -v
```

### Frontend Tests
```bash
cd frontend
npm test
```

## 📁 Project Structure

```
bookve/
├── backend/                 # FastAPI backend
│   ├── app/
│   │   ├── api/            # API endpoints
│   │   ├── core/           # Core functionality
│   │   ├── db/             # Database models
│   │   ├── models/         # Pydantic models
│   │   └── schemas/        # Data schemas
│   ├── Dockerfile          # Backend container
│   └── requirements.txt    # Python dependencies
├── frontend/               # React frontend
│   ├── src/
│   │   ├── components/     # React components
│   │   ├── pages/          # Page components
│   │   ├── services/       # API services
│   │   └── styles/         # CSS styles
│   ├── Dockerfile          # Frontend container
│   └── package.json        # Node dependencies
├── nginx/                  # Nginx configuration
├── monitoring/             # Monitoring scripts
├── scripts/                # Utility scripts
├── docker-compose.yml      # Development setup
├── docker-compose.prod.yml # Production setup
└── deploy.sh              # Deployment script
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests
5. Submit a pull request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🆘 Support

For support, email support@bookve.com or create an issue on GitHub.

## 🚀 Roadmap

- [ ] Mobile app (React Native)
- [ ] Social features (book clubs)
- [ ] Advanced analytics
- [ ] Integration with more book APIs
- [ ] Offline support
- [ ] Multi-language support 