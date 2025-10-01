#!/usr/bin/env python3
"""
BookVe Performance Monitoring Script
Tracks application performance metrics and generates reports.
"""

import asyncio
import httpx
import psutil
import docker
from datetime import datetime
import json
import os
from typing import Dict, Any

class PerformanceMonitor:
    def __init__(self):
        self.docker_client = docker.from_env()
        self.metrics_file = "/var/log/bookve/performance_metrics.json"
        
    def get_system_metrics(self) -> Dict[str, Any]:
        """Collect system-level metrics."""
        return {
            "timestamp": datetime.now().isoformat(),
            "cpu": {
                "percent": psutil.cpu_percent(interval=1),
                "count": psutil.cpu_count()
            },
            "memory": {
                "total": psutil.virtual_memory().total,
                "available": psutil.virtual_memory().available,
                "percent": psutil.virtual_memory().percent
            },
            "disk": {
                "total": psutil.disk_usage('/').total,
                "used": psutil.disk_usage('/').used,
                "percent": psutil.disk_usage('/').percent
            }
        }
    
    def get_container_metrics(self) -> Dict[str, Any]:
        """Collect Docker container metrics."""
        containers = {}
        
        for container in self.docker_client.containers.list():
            stats = container.stats(stream=False)
            
            # Calculate CPU percentage
            cpu_delta = stats['cpu_stats']['cpu_usage']['total_usage'] - \
                       stats['precpu_stats']['cpu_usage']['total_usage']
            system_delta = stats['cpu_stats']['system_cpu_usage'] - \
                          stats['precpu_stats']['system_cpu_usage']
            cpu_percent = (cpu_delta / system_delta) * 100.0
            
            # Calculate memory usage
            mem_usage = stats['memory_stats']['usage']
            mem_limit = stats['memory_stats']['limit']
            mem_percent = (mem_usage / mem_limit) * 100.0
            
            containers[container.name] = {
                "status": container.status,
                "cpu_percent": round(cpu_percent, 2),
                "memory": {
                    "usage_mb": round(mem_usage / 1024 / 1024, 2),
                    "limit_mb": round(mem_limit / 1024 / 1024, 2),
                    "percent": round(mem_percent, 2)
                }
            }
        
        return containers
    
    async def check_response_times(self) -> Dict[str, float]:
        """Measure API response times."""
        endpoints = {
            "health": "http://localhost:8000/health",
            "api_root": "http://localhost:8000/api/v1",
            "frontend": "http://localhost:3000"
        }
        
        response_times = {}
        async with httpx.AsyncClient() as client:
            for name, url in endpoints.items():
                try:
                    start = datetime.now()
                    response = await client.get(url, timeout=10)
                    end = datetime.now()
                    response_times[name] = (end - start).total_seconds() * 1000
                except:
                    response_times[name] = -1
        
        return response_times
    
    async def collect_metrics(self):
        """Collect all metrics."""
        metrics = {
            "system": self.get_system_metrics(),
            "containers": self.get_container_metrics(),
            "response_times": await self.check_response_times()
        }
        
        # Append to metrics file
        with open(self.metrics_file, 'a') as f:
            json.dump(metrics, f)
            f.write('\n')
        
        return metrics
    
    def generate_alert(self, metrics: Dict[str, Any]) -> bool:
        """Check if metrics warrant an alert."""
        alerts = []
        
        # Check system metrics
        if metrics['system']['cpu']['percent'] > 80:
            alerts.append(f"High CPU usage: {metrics['system']['cpu']['percent']}%")
        
        if metrics['system']['memory']['percent'] > 90:
            alerts.append(f"High memory usage: {metrics['system']['memory']['percent']}%")
        
        if metrics['system']['disk']['percent'] > 85:
            alerts.append(f"High disk usage: {metrics['system']['disk']['percent']}%")
        
        # Check container health
        for name, stats in metrics['containers'].items():
            if stats['status'] != 'running':
                alerts.append(f"Container {name} is not running")
            if stats['memory']['percent'] > 85:
                alerts.append(f"Container {name} high memory: {stats['memory']['percent']}%")
        
        # Check response times
        for endpoint, time in metrics['response_times'].items():
            if time < 0:
                alerts.append(f"Endpoint {endpoint} is not responding")
            elif time > 1000:  # 1 second
                alerts.append(f"Endpoint {endpoint} slow response: {time}ms")
        
        if alerts:
            print("🚨 ALERTS:")
            for alert in alerts:
                print(f"  - {alert}")
            return True
        
        return False

async def main():
    monitor = PerformanceMonitor()
    metrics = await monitor.collect_metrics()
    
    print(f"📊 Performance Metrics - {datetime.now()}")
    print("="*50)
    print(f"CPU: {metrics['system']['cpu']['percent']}%")
    print(f"Memory: {metrics['system']['memory']['percent']}%")
    print(f"Disk: {metrics['system']['disk']['percent']}%")
    print("\nContainers:")
    for name, stats in metrics['containers'].items():
        print(f"  {name}: {stats['status']} | "
              f"CPU: {stats['cpu_percent']}% | "
              f"Memory: {stats['memory']['percent']}%")
    
    monitor.generate_alert(metrics)

if __name__ == "__main__":
    asyncio.run(main()) 