#!/bin/bash

# BookVe MongoDB Backup Script

set -e

# Configuration
BACKUP_DIR="/home/ec2-user/backups"
MONGODB_URL="${MONGODB_URL}"
DATABASE_NAME="bookve"
RETENTION_DAYS=7
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="bookve_backup_${TIMESTAMP}"

# AWS S3 Configuration (optional)
S3_BUCKET="${S3_BACKUP_BUCKET}"
AWS_REGION="${AWS_REGION:-us-east-1}"

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${GREEN}Starting BookVe backup...${NC}"

# Create backup directory if it doesn't exist
mkdir -p ${BACKUP_DIR}

# Perform MongoDB backup
echo "Backing up MongoDB database..."
mongodump \
  --uri="${MONGODB_URL}" \
  --db="${DATABASE_NAME}" \
  --out="${BACKUP_DIR}/${BACKUP_NAME}" \
  --gzip

# Create tar archive
echo "Creating archive..."
cd ${BACKUP_DIR}
tar -czf "${BACKUP_NAME}.tar.gz" "${BACKUP_NAME}"
rm -rf "${BACKUP_NAME}"

# Upload to S3 if configured
if [ ! -z "${S3_BUCKET}" ]; then
    echo "Uploading to S3..."
    aws s3 cp \
      "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz" \
      "s3://${S3_BUCKET}/mongodb-backups/${BACKUP_NAME}.tar.gz" \
      --region ${AWS_REGION}
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}Backup uploaded to S3 successfully${NC}"
        # Remove local backup after successful S3 upload
        rm "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz"
    else
        echo -e "${RED}Failed to upload backup to S3${NC}"
    fi
fi

# Clean up old backups
echo "Cleaning up old backups..."
find ${BACKUP_DIR} -name "bookve_backup_*.tar.gz" -mtime +${RETENTION_DAYS} -delete

# Clean up old S3 backups if configured
if [ ! -z "${S3_BUCKET}" ]; then
    echo "Cleaning up old S3 backups..."
    aws s3 ls "s3://${S3_BUCKET}/mongodb-backups/" --region ${AWS_REGION} | \
    while read -r line; do
        createDate=$(echo $line | awk '{print $1" "$2}')
        createDate=$(date -d "$createDate" +%s)
        olderThan=$(date -d "${RETENTION_DAYS} days ago" +%s)
        if [[ $createDate -lt $olderThan ]]; then
            fileName=$(echo $line | awk '{print $4}')
            if [[ $fileName == bookve_backup_* ]]; then
                aws s3 rm "s3://${S3_BUCKET}/mongodb-backups/$fileName" --region ${AWS_REGION}
                echo "Deleted old backup: $fileName"
            fi
        fi
    done
fi

echo -e "${GREEN}Backup completed successfully!${NC}"

# Send notification (optional)
if [ ! -z "${SLACK_WEBHOOK_URL}" ]; then
    curl -X POST -H 'Content-type: application/json' \
      --data "{\"text\":\"✅ BookVe backup completed successfully - ${BACKUP_NAME}\"}" \
      ${SLACK_WEBHOOK_URL}
fi 