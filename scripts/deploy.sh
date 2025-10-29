#!/bin/bash

# Deployment script for ECS Canary deployments
# Usage: ./deploy.sh <version>

set -e

VERSION=${1:-"1.0.0"}
REGION=${AWS_REGION:-"us-east-1"}

echo "🚀 Starting deployment for version: $VERSION"
echo "📍 Region: $REGION"

# Get AWS account ID
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
echo "🔑 Account ID: $ACCOUNT_ID"

# Get ECR repository URI from CDK outputs
ECR_URI=$(aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ECRRepositoryUri`].OutputValue' \
  --output text \
  --region $REGION)

if [ -z "$ECR_URI" ]; then
  echo "❌ Error: Could not find ECR repository URI. Make sure the CDK stack is deployed."
  exit 1
fi

echo "📦 ECR Repository: $ECR_URI"

# Login to ECR
echo "🔐 Logging in to ECR..."
aws ecr get-login-password --region $REGION | \
  docker login --username AWS --password-stdin $ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com

# Build Docker image
echo "🏗️  Building Docker image..."
cd ../server
docker build -t tasks-api:$VERSION .

# Tag image
echo "🏷️  Tagging image..."
docker tag tasks-api:$VERSION $ECR_URI:$VERSION
docker tag tasks-api:$VERSION $ECR_URI:latest

# Push to ECR
echo "⬆️  Pushing image to ECR..."
docker push $ECR_URI:$VERSION
docker push $ECR_URI:latest

# Get cluster and service names
CLUSTER_NAME=$(aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ClusterName`].OutputValue' \
  --output text \
  --region $REGION)

SERVICE_NAME=$(aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ServiceName`].OutputValue' \
  --output text \
  --region $REGION)

echo "🎯 Cluster: $CLUSTER_NAME"
echo "🎯 Service: $SERVICE_NAME"

# Get current task definition
echo "📋 Getting current task definition..."
TASK_DEF_ARN=$(aws ecs describe-services \
  --cluster $CLUSTER_NAME \
  --services $SERVICE_NAME \
  --region $REGION \
  --query 'services[0].taskDefinition' \
  --output text)

echo "📄 Current task definition: $TASK_DEF_ARN"

# Describe current task definition and create new one
TASK_DEF_JSON=$(aws ecs describe-task-definition \
  --task-definition $TASK_DEF_ARN \
  --region $REGION \
  --query 'taskDefinition')

# Create new task definition with updated image
NEW_TASK_DEF=$(echo $TASK_DEF_JSON | jq --arg IMAGE "$ECR_URI:$VERSION" --arg VERSION "$VERSION" '
  .containerDefinitions[0].image = $IMAGE |
  .containerDefinitions[0].environment = (
    .containerDefinitions[0].environment | 
    map(if .name == "APP_VERSION" then .value = $VERSION else . end)
  ) |
  del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities, .registeredAt, .registeredBy)
')

echo "📝 Registering new task definition..."
echo $NEW_TASK_DEF > /tmp/new-task-def.json
NEW_TASK_DEF_ARN=$(aws ecs register-task-definition \
  --region $REGION \
  --cli-input-json file:///tmp/new-task-def.json \
  --query 'taskDefinition.taskDefinitionArn' \
  --output text)

echo "✅ New task definition registered: $NEW_TASK_DEF_ARN"

# Get CodeDeploy application and deployment group
CODEDEPLOY_APP=$(aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`CodeDeployApplication`].OutputValue' \
  --output text \
  --region $REGION)

DEPLOYMENT_GROUP=$(aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`CodeDeployDeploymentGroup`].OutputValue' \
  --output text \
  --region $REGION)

echo "🚀 CodeDeploy Application: $CODEDEPLOY_APP"
echo "🚀 Deployment Group: $DEPLOYMENT_GROUP"

# Create appspec.yaml content
APPSPEC=$(cat <<EOF
{
  "version": 0.0,
  "Resources": [
    {
      "TargetService": {
        "Type": "AWS::ECS::Service",
        "Properties": {
          "TaskDefinition": "$NEW_TASK_DEF_ARN",
          "LoadBalancerInfo": {
            "ContainerName": "tasks-api",
            "ContainerPort": 8080
          }
        }
      }
    }
  ]
}
EOF
)

# Create deployment
echo "🎬 Creating CodeDeploy deployment..."
DEPLOYMENT_ID=$(aws deploy create-deployment \
  --application-name $CODEDEPLOY_APP \
  --deployment-group-name $DEPLOYMENT_GROUP \
  --revision "{\"revisionType\":\"AppSpecContent\",\"appSpecContent\":{\"content\":\"$(echo $APPSPEC | jq -c . | sed 's/"/\\"/g')\"}}" \
  --region $REGION \
  --query 'deploymentId' \
  --output text)

echo "✅ Deployment created: $DEPLOYMENT_ID"
echo ""
echo "📊 Monitor deployment:"
echo "   aws deploy get-deployment --deployment-id $DEPLOYMENT_ID --region $REGION"
echo ""
echo "🌐 Production URL:"
aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ProductionURL`].OutputValue' \
  --output text \
  --region $REGION
echo ""
echo "🧪 Test URL:"
aws cloudformation describe-stacks \
  --stack-name CanaryTasksApiStack \
  --query 'Stacks[0].Outputs[?OutputKey==`TestURL`].OutputValue' \
  --output text \
  --region $REGION
echo ""
echo "✨ Deployment initiated! Canary deployment will:"
echo "   1. Deploy to 10% of traffic"
echo "   2. Wait 5 minutes and monitor CloudWatch alarms"
echo "   3. If healthy, deploy to remaining 90%"
echo "   4. If unhealthy, automatically rollback"
