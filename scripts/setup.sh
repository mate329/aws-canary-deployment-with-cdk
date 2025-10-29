#!/bin/bash

# Quick setup script
# This script helps you get started quickly

set -e

echo "🚀 ECS Canary Deployment - Quick Setup"
echo ""

# Check prerequisites
echo "Checking prerequisites..."

command -v aws >/dev/null 2>&1 || { echo "❌ AWS CLI not found. Please install it first."; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "❌ Docker not found. Please install it first."; exit 1; }
command -v node >/dev/null 2>&1 || { echo "❌ Node.js not found. Please install it first."; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "❌ Python3 not found. Please install it first."; exit 1; }

echo "✅ All prerequisites found!"
echo ""

# Check AWS credentials
echo "Checking AWS credentials..."
aws sts get-caller-identity >/dev/null 2>&1 || { echo "❌ AWS credentials not configured. Run 'aws configure' first."; exit 1; }
echo "✅ AWS credentials configured!"
echo ""

# Install CDK CLI if not present
if ! command -v cdk >/dev/null 2>&1; then
  echo "📦 Installing AWS CDK CLI..."
  npm install -g aws-cdk
  echo "✅ CDK CLI installed!"
else
  echo "✅ CDK CLI already installed!"
fi
echo ""

# Set up Python virtual environment for CDK
echo "Setting up Python environment for CDK..."
cd cdk
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt
echo "✅ Python environment ready!"
echo ""

# Bootstrap CDK (if needed)
REGION=${AWS_REGION:-"eu-central-1"}
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

echo "🔧 CDK Configuration:"
echo "   Account: $ACCOUNT"
echo "   Region: $REGION"
echo ""

read -p "Do you want to bootstrap CDK in this account/region? (y/n) " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
  echo "Bootstrapping CDK..."
  cdk bootstrap aws://$ACCOUNT/$REGION
  echo "✅ CDK bootstrapped!"
else
  echo "⏭️  Skipping CDK bootstrap"
fi
echo ""

# Deploy infrastructure
read -p "Do you want to deploy the infrastructure now? (y/n) " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
  echo "🚀 Deploying infrastructure..."
  cdk deploy --require-approval never
  echo "✅ Infrastructure deployed!"
  echo ""
  
  # Get ECR repository URI
  ECR_URI=$(aws cloudformation describe-stacks \
    --stack-name CanaryTasksApiStack \
    --query 'Stacks[0].Outputs[?OutputKey==`ECRRepositoryUri`].OutputValue' \
    --output text \
    --region $REGION)
  
  echo "📦 ECR Repository: $ECR_URI"
  echo ""
  
  # Build and push Docker image
  read -p "Do you want to build and push the Docker image now? (y/n) " -n 1 -r
  echo ""
  if [[ $REPLY =~ ^[Yy]$ ]]; then
    cd ../scripts
    chmod +x deploy.sh
    ./deploy.sh 1.0.0
    echo ""
    echo "✅ Application deployed!"
  fi
else
  echo "⏭️  Skipping infrastructure deployment"
fi

deactivate
cd ..

echo ""
echo "═══════════════════════════════════════════════════"
echo "  Setup Complete!"
echo "═══════════════════════════════════════════════════"
echo ""
echo "Next steps:"
echo "  1. Test the API: ./scripts/test-api.sh"
echo "  2. Deploy updates: ./scripts/deploy.sh <version>"
echo "  3. Monitor: ./scripts/monitor-deployment.sh <deployment-id>"
echo ""
echo "Documentation: See README.md for more details"
echo ""
