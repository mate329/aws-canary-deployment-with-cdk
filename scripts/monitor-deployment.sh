#!/bin/bash

# Monitor deployment script
# Usage: ./monitor-deployment.sh <deployment-id>

set -e

DEPLOYMENT_ID=$1
REGION=${AWS_REGION:-"us-east-1"}

if [ -z "$DEPLOYMENT_ID" ]; then
  echo "Usage: $0 <deployment-id>"
  exit 1
fi

echo "📊 Monitoring deployment: $DEPLOYMENT_ID"
echo "🔄 Press Ctrl+C to stop monitoring"
echo ""

while true; do
  # Get deployment info
  DEPLOYMENT_INFO=$(aws deploy get-deployment \
    --deployment-id $DEPLOYMENT_ID \
    --region $REGION \
    --query 'deploymentInfo' \
    --output json)
  
  STATUS=$(echo $DEPLOYMENT_INFO | jq -r '.status')
  
  clear
  echo "═══════════════════════════════════════════════════"
  echo "  Deployment Status"
  echo "═══════════════════════════════════════════════════"
  echo ""
  echo "Deployment ID: $DEPLOYMENT_ID"
  echo "Status: $STATUS"
  echo ""
  
  # Show overview
  echo $DEPLOYMENT_INFO | jq '{
    application: .applicationName,
    deploymentGroup: .deploymentGroupName,
    status: .status,
    creator: .creator,
    createTime: .createTime,
    completeTime: .completeTime
  }'
  
  echo ""
  echo "═══════════════════════════════════════════════════"
  echo "  Deployment Overview"
  echo "═══════════════════════════════════════════════════"
  echo ""
  
  echo $DEPLOYMENT_INFO | jq '.deploymentOverview'
  
  # Check if deployment is complete
  if [ "$STATUS" = "Succeeded" ]; then
    echo ""
    echo "✅ Deployment succeeded!"
    exit 0
  elif [ "$STATUS" = "Failed" ]; then
    echo ""
    echo "❌ Deployment failed!"
    echo ""
    echo "Error information:"
    echo $DEPLOYMENT_INFO | jq '.errorInformation'
    exit 1
  elif [ "$STATUS" = "Stopped" ]; then
    echo ""
    echo "⚠️  Deployment stopped!"
    exit 1
  fi
  
  # Wait before next check
  sleep 10
done
