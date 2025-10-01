#!/usr/bin/env python3
"""
BookVe Health Check Script
Monitors the health of the BookVe application and sends alerts if needed.
"""

import asyncio
import httpx
import smtplib
from email.mime.text import MIMEText
from datetime import datetime
import logging
import os
from typing import Dict, List

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration
HEALTH_CHECK_URLS = {
    "backend": os.getenv("BACKEND_URL", "http://localhost:8000") + "/health",
    "frontend": os.getenv("FRONTEND_URL", "http://localhost:3000"),
}

ALERT_EMAIL = os.getenv("ALERT_EMAIL", "admin@bookve.com")
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

# Health check thresholds
TIMEOUT_SECONDS = 10
MAX_RETRIES = 3
RETRY_DELAY = 5


class HealthChecker:
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        self.failures: Dict[str, int] = {}
    
    async def check_service(self, name: str, url: str) -> bool:
        """Check if a service is healthy."""
        for attempt in range(MAX_RETRIES):
            try:
                response = await self.client.get(url)
                if response.status_code == 200:
                    logger.info(f"✅ {name} is healthy")
                    self.failures[name] = 0
                    return True
                else:
                    logger.warning(f"⚠️ {name} returned status code: {response.status_code}")
            except Exception as e:
                logger.error(f"❌ {name} health check failed: {str(e)}")
            
            if attempt < MAX_RETRIES - 1:
                await asyncio.sleep(RETRY_DELAY)
        
        # Service is unhealthy
        self.failures[name] = self.failures.get(name, 0) + 1
        return False
    
    async def check_all_services(self) -> Dict[str, bool]:
        """Check all services concurrently."""
        tasks = [
            self.check_service(name, url)
            for name, url in HEALTH_CHECK_URLS.items()
        ]
        results = await asyncio.gather(*tasks)
        
        return {
            name: result
            for name, result in zip(HEALTH_CHECK_URLS.keys(), results)
        }
    
    def send_alert(self, failed_services: List[str]):
        """Send email alert for failed services."""
        if not all([SMTP_USERNAME, SMTP_PASSWORD, ALERT_EMAIL]):
            logger.warning("Email configuration not set, skipping alert")
            return
        
        subject = f"🚨 BookVe Health Check Alert - {len(failed_services)} services down"
        body = f"""
BookVe Health Check Alert

The following services are not responding:
{chr(10).join(f'- {service}' for service in failed_services)}

Timestamp: {datetime.now().isoformat()}

Please investigate immediately.

---
This is an automated alert from the BookVe monitoring system.
        """
        
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = SMTP_USERNAME
        msg['To'] = ALERT_EMAIL
        
        try:
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
                server.starttls()
                server.login(SMTP_USERNAME, SMTP_PASSWORD)
                server.send_message(msg)
            logger.info(f"Alert sent to {ALERT_EMAIL}")
        except Exception as e:
            logger.error(f"Failed to send alert email: {str(e)}")
    
    async def run(self):
        """Run health checks and send alerts if needed."""
        logger.info("🏥 Starting BookVe health check...")
        
        results = await self.check_all_services()
        failed_services = [name for name, healthy in results.items() if not healthy]
        
        if failed_services:
            logger.error(f"❌ {len(failed_services)} services are unhealthy")
            
            # Only send alert if services have failed multiple times
            persistent_failures = [
                name for name in failed_services
                if self.failures.get(name, 0) >= 3
            ]
            
            if persistent_failures:
                self.send_alert(persistent_failures)
        else:
            logger.info("✅ All services are healthy")
        
        await self.client.aclose()


async def main():
    checker = HealthChecker()
    await checker.run()


if __name__ == "__main__":
    asyncio.run(main()) 