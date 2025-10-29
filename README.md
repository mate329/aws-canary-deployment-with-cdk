# ECS Canary Deployment with AWS CDK

A production-ready Task Management API deployed on AWS ECS Fargate with automated canary deployments and rollback capabilities.

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Application Load Balancer               │
│  ┌─────────────────────┐    ┌─────────────────────┐        │
│  │ Prod Listener :80   │    │ Test Listener :8080 │        │
│  └──────────┬──────────┘    └──────────┬──────────┘        │
└─────────────┼──────────────────────────┼───────────────────┘
              │                          │
       ┌──────▼──────┐            ┌──────▼──────┐
       │Target Group │            │Target Group │
       │    Blue     │            │    Green    │
       └──────┬──────┘            └──────┬──────┘
              │                          │
         ┌────▼─────────────────────────▼────┐
         │      ECS Fargate Service          │
         │   (CodeDeploy Blue/Green)         │
         └────┬──────────────────────────────┘
              │
    ┌─────────▼─────────┐
    │  CloudWatch       │
    │  Alarms           │
    │  - Unhealthy Hosts│
    │  - Response Time  │
    └───────────────────┘
              │
    ┌─────────▼─────────┐
    │  CodeDeploy       │
    │  Auto Rollback    │
    └───────────────────┘
```

## ✨ Features

- **ECS Fargate**: Serverless container deployment (no EC2 management)
- **Canary Deployments**: Gradual traffic shifting (10% → 90%)
- **Automated Rollback**: CloudWatch alarms trigger automatic rollback
- **Health Monitoring**: Built-in health checks and metrics
- **Blue/Green Deployment**: Zero-downtime deployments
- **Cost Optimized**: Designed to maximize AWS free tier usage

## 📋 Prerequisites

- AWS Account with CLI configured
- Docker installed
- Python 3.9+
- Node.js (for AWS CDK CLI)
- Git

## 🚀 Quick Start

### 1. Install Dependencies

```bash
# Install AWS CDK CLI (if not already installed)
npm install -g aws-cdk

# Install Python dependencies for CDK
cd cdk
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Bootstrap CDK (First Time Only)

```bash
cdk bootstrap aws://ACCOUNT-ID/REGION
```

### 3. Deploy Infrastructure

```bash
# From the cdk directory
cdk deploy
```

This will create:
- VPC resources (using default VPC)
- ECR repository
- ECS cluster and service
- Application Load Balancer
- CodeDeploy application
- CloudWatch alarms
- All necessary IAM roles

### 4. Build and Push Docker Image

```bash
# Get ECR login credentials
aws ecr get-login-password --region REGION | docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com

# Build and tag the image
cd ../server
docker build -t tasks-api .
docker tag tasks-api:latest ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/tasks-api:latest

# Push to ECR
docker push ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/tasks-api:latest
```

### 5. Trigger Initial Deployment

After pushing the first image, ECS will automatically pull and deploy it.

## 📦 Deploying Updates (Canary)

### Option 1: Using Helper Script

```bash
./scripts/deploy.sh 1.1.0
```

### Option 2: Manual Deployment

```bash
# 1. Update APP_VERSION in server/main.py
# 2. Build new Docker image
docker build -t tasks-api:1.1.0 ./server
docker tag tasks-api:1.1.0 ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/tasks-api:1.1.0
docker push ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/tasks-api:1.1.0

# 3. Update ECS task definition and trigger deployment
aws ecs describe-task-definition \
  --task-definition tasks-api \
  --query 'taskDefinition' > task-def.json

# Update the image in task-def.json, then:
aws ecs register-task-definition --cli-input-json file://task-def.json

# 4. Create CodeDeploy deployment
aws deploy create-deployment \
  --application-name tasks-api-app \
  --deployment-group-name tasks-api-deployment-group \
  --deployment-config-name CodeDeployDefault.ECSCanary10Percent5Minutes
```

## 🔄 Canary Deployment Flow

1. **Push new image** to ECR with new tag
2. **CodeDeploy creates** new task set with updated image
3. **10% traffic** shifted to new version (canary)
4. **5 minute wait** - CloudWatch monitors:
   - Unhealthy host count
   - Response time
   - HTTP error rates
5. **If healthy**: Shift remaining 90% of traffic
6. **If unhealthy**: Automatic rollback to previous version
7. **Cleanup**: Old task set terminated after 5 minutes

## 📊 Monitoring

### CloudWatch Alarms

Two alarms monitor deployment health:

1. **Unhealthy Host Alarm**: Triggers if any target is unhealthy
2. **Response Time Alarm**: Triggers if latency exceeds 1 second

Both alarms will cause automatic rollback if triggered during deployment.

### Viewing Logs

```bash
# Stream logs from CloudWatch
aws logs tail /ecs/tasks-api --follow

# Or use the AWS Console:
# CloudWatch → Log Groups → /ecs/tasks-api
```

### Deployment Status

```bash
# Check current deployment
aws deploy get-deployment \
  --deployment-id <deployment-id>

# List recent deployments
aws deploy list-deployments \
  --application-name tasks-api-app \
  --deployment-group-name tasks-api-deployment-group
```

## 🧪 Testing

### Access the API

After deployment, get the Load Balancer URL from CDK outputs:

```bash
# Production endpoint (port 80)
curl http://<ALB-DNS>/health

# Test endpoint (port 8080) - for canary testing
curl http://<ALB-DNS>:8080/health

# Create a task
curl -X POST http://<ALB-DNS>/tasks \
  -H "Content-Type: application/json" \
  -d '{"title": "Test Task", "description": "Testing canary deployment"}'

# List tasks
curl http://<ALB-DNS>/tasks

# Check version
curl http://<ALB-DNS>/version
```

### Load Testing

```bash
# Install hey (HTTP load generator)
# brew install hey  # macOS
# or download from https://github.com/rakyll/hey

# Generate load
hey -n 1000 -c 10 http://<ALB-DNS>/health
```

## 💰 Cost Optimization

This setup is optimized for AWS Free Tier:

- **ECS Fargate**: 1 task × 0.25 vCPU × 0.5 GB RAM (free tier eligible)
- **ALB**: First 750 hours/month free (first year)
- **ECR**: 500 MB storage free
- **CloudWatch**: 10 custom metrics free
- **Data Transfer**: First 100 GB/month free
- **No NAT Gateway**: Uses public subnets to avoid $0.045/hour charge

**Estimated monthly cost**: ~$0-5 (after free tier benefits)

## 🛠️ Configuration

### Canary Deployment Timing

Edit `cdk/stacks/ecs_canary_stack.py`:

```python
deployment_config=codedeploy.EcsDeploymentConfig.CANARY_10_PERCENT_5_MINUTES
```

Available options:
- `CANARY_10_PERCENT_5_MINUTES` (10% for 5 min, then 90%)
- `CANARY_10_PERCENT_15_MINUTES` (10% for 15 min, then 90%)
- `LINEAR_10_PERCENT_EVERY_1_MINUTES` (10% every 1 min)
- `LINEAR_10_PERCENT_EVERY_3_MINUTES` (10% every 3 min)
- `ALL_AT_ONCE` (immediate, no canary)

### Scaling

Edit task count in `ecs_canary_stack.py`:

```python
desired_count=1,  # Increase for more tasks
```

Or enable auto-scaling:

```python
scaling = ecs_service.auto_scale_task_count(max_capacity=10)
scaling.scale_on_cpu_utilization(
    "CpuScaling",
    target_utilization_percent=70,
)
```

### Alarm Thresholds

Customize in `ecs_canary_stack.py`:

```python
threshold=1,  # Unhealthy host count
threshold=1000,  # Response time in ms
```

## 🔧 Troubleshooting

### Deployment Fails

```bash
# Check ECS service events
aws ecs describe-services \
  --cluster tasks-api-cluster \
  --services tasks-api-service

# Check task status
aws ecs list-tasks --cluster tasks-api-cluster
aws ecs describe-tasks --cluster tasks-api-cluster --tasks <task-arn>
```

### Health Check Failures

```bash
# Check target group health
aws elbv2 describe-target-health \
  --target-group-arn <target-group-arn>

# Test health endpoint locally
docker run -p 8080:8080 tasks-api:latest
curl http://localhost:8080/health
```

### Rollback Triggered

1. Check CloudWatch alarms in AWS Console
2. Review deployment events in CodeDeploy
3. Check ECS task logs in CloudWatch Logs
4. Verify Docker image health

## 📁 Project Structure

```
.
├── server/
│   ├── main.py              # FastAPI application
│   ├── requirements.txt     # Python dependencies
│   ├── Dockerfile           # Container image definition
│   └── .dockerignore        # Docker ignore patterns
├── cdk/
│   ├── app.py               # CDK app entry point
│   ├── cdk.json             # CDK configuration
│   ├── requirements.txt     # CDK dependencies
│   └── stacks/
│       └── ecs_canary_stack.py  # ECS infrastructure stack
├── scripts/
│   ├── deploy.sh            # Deployment helper script
│   └── test-api.sh          # API testing script
└── README.md
```

## 🔐 Security Considerations

For production use, consider:

1. **Use HTTPS**: Add ACM certificate to ALB
2. **Restrict Security Groups**: Limit inbound access
3. **Use Private Subnets**: Add NAT Gateway for enhanced security
4. **Secrets Management**: Use AWS Secrets Manager for sensitive data
5. **Enable Container Insights**: Better monitoring (costs apply)
6. **WAF**: Add AWS WAF to ALB
7. **VPC Endpoints**: For private ECR access

## 🧹 Cleanup

```bash
# Delete all resources
cd cdk
cdk destroy

# Delete ECR images manually
aws ecr batch-delete-image \
  --repository-name tasks-api \
  --image-ids imageTag=latest imageTag=1.0.0
```

## 📚 Additional Resources

- [AWS ECS Documentation](https://docs.aws.amazon.com/ecs/)
- [AWS CodeDeploy for ECS](https://docs.aws.amazon.com/codedeploy/latest/userguide/deployment-steps-ecs.html)
- [AWS CDK Python Reference](https://docs.aws.amazon.com/cdk/api/v2/python/)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)

## 📝 License

MIT License - feel free to use this for your own projects!

## 🤝 Contributing

Contributions welcome! Please open an issue or PR.

---

**Happy Deploying! 🚀**
