#!/usr/bin/env python3
import os
import aws_cdk as cdk

from aws_cdk import (
    App, Stack,
    Duration,
    RemovalPolicy,
    CfnOutput,
    aws_ec2 as ec2,
    aws_ecs as ecs,
    aws_ecr as ecr,
    aws_ecs_patterns as ecs_patterns,
    aws_logs as logs,
    aws_iam as iam,
    aws_cloudwatch as cloudwatch,
    aws_codedeploy as codedeploy,
    aws_elasticloadbalancingv2 as elbv2,
)
from constructs import Construct


class EcsCanaryStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # VPC - Use default VPC to stay in free tier
        # If you want a new VPC, uncomment the following and comment the lookup
        # vpc = ec2.Vpc(
        #     self, "TasksApiVPC",
        #     max_azs=2,  # Use 2 AZs for high availability
        #     nat_gateways=0,  # No NAT gateways to save costs
        #     subnet_configuration=[
        #         ec2.SubnetConfiguration(
        #             name="Public",
        #             subnet_type=ec2.SubnetType.PUBLIC,
        #             cidr_mask=24
        #         )
        #     ]
        # )
        
        # Using default VPC (free tier friendly)
        vpc = ec2.Vpc.from_lookup(self, "DefaultVPC", is_default=True)

        # ECR Repository for Docker images
        ecr_repository = ecr.Repository.from_repository_name(
            self,
            "TasksApiRepository",
            repository_name="tasks-api"
        )

        # ECS Cluster
        cluster = ecs.Cluster(
            self,
            "TasksApiCluster",
            cluster_name="tasks-api-cluster",
            vpc=vpc,
            container_insights=False,  # Disabled to reduce costs
        )

        # Task Definition
        task_definition = ecs.FargateTaskDefinition(
            self,
            "TasksApiTaskDef",
            memory_limit_mib=512,  # Minimum for Fargate (free tier eligible)
            cpu=256,  # Minimum for Fargate (free tier eligible)
        )

        # CloudWatch Log Group
        log_group = logs.LogGroup(
            self,
            "TasksApiLogGroup",
            log_group_name="/ecs/tasks-api",
            removal_policy=RemovalPolicy.DESTROY,
            retention=logs.RetentionDays.ONE_WEEK,  # Short retention to save costs
        )

        # Container Definition
        container = task_definition.add_container(
            "TasksApiContainer",
            container_name="tasks-api",
            image=ecs.ContainerImage.from_ecr_repository(ecr_repository, tag="latest"),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="tasks-api",
                log_group=log_group,
            ),
            environment={
                "APP_VERSION": "1.0.0",
                "ENVIRONMENT": "production",
            },
            port_mappings=[
                ecs.PortMapping(
                    container_port=8080,
                    protocol=ecs.Protocol.TCP,
                )
            ],
            health_check=ecs.HealthCheck(
                command=["CMD-SHELL", "curl -f http://localhost:8080/health || exit 1"],
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                retries=3,
                start_period=Duration.seconds(60),
            ),
        )

        # Security Group for ECS Tasks
        ecs_security_group = ec2.SecurityGroup(
            self,
            "EcsSecurityGroup",
            vpc=vpc,
            description="Security group for ECS tasks",
            allow_all_outbound=True,
        )

        # Allow inbound traffic on port 8080 from anywhere (for demo - restrict in production)
        ecs_security_group.add_ingress_rule(
            peer=ec2.Peer.any_ipv4(),
            connection=ec2.Port.tcp(8080),
            description="Allow inbound HTTP traffic",
        )

        # Application Load Balancer
        alb = elbv2.ApplicationLoadBalancer(
            self,
            "TasksApiALB",
            vpc=vpc,
            internet_facing=True,
            deletion_protection=False,  # For demo purposes
        )

        # Target Group 1 (Blue/Green deployment)
        target_group_1 = elbv2.ApplicationTargetGroup(
            self,
            "TasksApiTG1",
            vpc=vpc,
            port=8080,
            protocol=elbv2.ApplicationProtocol.HTTP,
            target_type=elbv2.TargetType.IP,
            health_check=elbv2.HealthCheck(
                path="/health",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
            deregistration_delay=Duration.seconds(30),
        )

        # Target Group 2 (for Blue/Green)
        target_group_2 = elbv2.ApplicationTargetGroup(
            self,
            "TasksApiTG2",
            vpc=vpc,
            port=8080,
            protocol=elbv2.ApplicationProtocol.HTTP,
            target_type=elbv2.TargetType.IP,
            health_check=elbv2.HealthCheck(
                path="/health",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
            deregistration_delay=Duration.seconds(30),
        )

        # Production Listener
        prod_listener = alb.add_listener(
            "ProdListener",
            port=80,
            protocol=elbv2.ApplicationProtocol.HTTP,
            default_target_groups=[target_group_1],
        )

        # Test Listener (for canary testing)
        test_listener = alb.add_listener(
            "TestListener",
            port=8080,
            protocol=elbv2.ApplicationProtocol.HTTP,
            default_target_groups=[target_group_2],
        )

        # ECS Service with CodeDeploy Blue/Green deployment
        ecs_service = ecs.FargateService(
            self,
            "TasksApiService",
            cluster=cluster,
            task_definition=task_definition,
            desired_count=1,  # Start with 1 task (free tier friendly)
            deployment_controller=ecs.DeploymentController(
                type=ecs.DeploymentControllerType.CODE_DEPLOY
            ),
            security_groups=[ecs_security_group],
            assign_public_ip=True,  # Required when using public subnets without NAT
            health_check_grace_period=Duration.seconds(60),
        )

        # Attach service to target group
        ecs_service.attach_to_application_target_group(target_group_1)

        # CloudWatch Alarms for automated rollback
        # NOTE: Monitor target_group_2 (Green/New) since that's where canary traffic goes
        # SENSITIVE CONFIGURATION: Rapid detection for fast rollback
        
        # Alarm 1: Unhealthy host count on BLUE target group (production baseline)
        unhealthy_host_alarm_tg1 = cloudwatch.Alarm(
            self,
            "UnhealthyHostAlarmTG1",
            metric=target_group_1.metrics.unhealthy_host_count(
                statistic="Maximum",  # Use Maximum to catch any unhealthy host immediately
                period=Duration.seconds(30),  # Check every 30 seconds (more frequent)
            ),
            evaluation_periods=1,  # Trigger immediately after 1 period
            threshold=0,  # Trigger if ANY host becomes unhealthy (>0)
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="Triggers IMMEDIATELY if any unhealthy hosts in Blue TG",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        # Alarm 2: Unhealthy host count on GREEN target group (NEW VERSION - CRITICAL)
        unhealthy_host_alarm_tg2 = cloudwatch.Alarm(
            self,
            "UnhealthyHostAlarmTG2",
            metric=target_group_2.metrics.unhealthy_host_count(
                statistic="Maximum",  # Use Maximum to catch any unhealthy host immediately
                period=Duration.seconds(30),  # Check every 30 seconds (more frequent)
            ),
            evaluation_periods=1,  # Trigger immediately after 1 period
            threshold=0,  # Trigger if ANY host becomes unhealthy (>0)
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="Triggers IMMEDIATELY if any unhealthy hosts in Green TG (NEW VERSION)",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        # Alarm 3: HTTP 5xx errors on GREEN target group
        http_5xx_alarm_tg2 = cloudwatch.Alarm(
            self,
            "Http5xxAlarmTG2",
            metric=target_group_2.metric_http_code_target(
                code=elbv2.HttpCodeTarget.TARGET_5XX_COUNT,
                statistic="Sum",
                period=Duration.seconds(30),  # Check every 30 seconds
            ),
            evaluation_periods=1,  # Trigger immediately after 1 period
            threshold=2,  # More than 2 errors in 30 seconds (very sensitive)
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="Triggers if more than 2x 5xx errors in 30s on Green TG (NEW VERSION)",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        # Alarm 4: Response time on GREEN target group
        response_time_alarm_tg2 = cloudwatch.Alarm(
            self,
            "ResponseTimeAlarmTG2",
            metric=target_group_2.metrics.target_response_time(
                statistic="Average",
                period=Duration.seconds(30),  # Check every 30 seconds
            ),
            evaluation_periods=1,  # Trigger immediately after 1 period
            threshold=1.5,  # 1.5 seconds (more sensitive than 2s)
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="Triggers if response time exceeds 1.5s on Green TG (NEW VERSION)",
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )

        # IAM Role for CodeDeploy
        codedeploy_role = iam.Role(
            self,
            "CodeDeployRole",
            assumed_by=iam.ServicePrincipal("codedeploy.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AWSCodeDeployRoleForECS")
            ],
        )

        # CodeDeploy Application
        codedeploy_app = codedeploy.EcsApplication(
            self,
            "TasksApiCodeDeployApp",
            application_name="tasks-api-app",
        )

        # CodeDeploy Deployment Group with Canary Configuration
        deployment_group = codedeploy.EcsDeploymentGroup(
            self,
            "TasksApiDeploymentGroup",
            application=codedeploy_app,
            deployment_group_name="tasks-api-deployment-group",
            service=ecs_service,
            blue_green_deployment_config=codedeploy.EcsBlueGreenDeploymentConfig(
                blue_target_group=target_group_1,
                green_target_group=target_group_2,
                listener=prod_listener,
                test_listener=test_listener,
                termination_wait_time=Duration.minutes(5),  # Time before terminating old tasks
            ),
            deployment_config=codedeploy.EcsDeploymentConfig.CANARY_10_PERCENT_5_MINUTES,
            # This will:
            # 1. Shift 10% of traffic to new version
            # 2. Wait 5 minutes
            # 3. If no alarms triggered, shift remaining 90%
            alarms=[
                unhealthy_host_alarm_tg1,
                unhealthy_host_alarm_tg2,  # Critical: Monitor GREEN target group
                http_5xx_alarm_tg2,        # Monitor 5xx errors on new version
                response_time_alarm_tg2,   # Monitor response time on new version
            ],
            auto_rollback=codedeploy.AutoRollbackConfig(
                failed_deployment=True,
                stopped_deployment=True,
                deployment_in_alarm=True,  # Rollback if CloudWatch alarms trigger
            ),
            role=codedeploy_role,
        )

        # Outputs
        CfnOutput(
            self,
            "ECRRepositoryUri",
            value=ecr_repository.repository_uri,
            description="ECR Repository URI",
            export_name="TasksApiECRUri",
        )

        CfnOutput(
            self,
            "LoadBalancerDNS",
            value=alb.load_balancer_dns_name,
            description="Application Load Balancer DNS Name",
            export_name="TasksApiALBDNS",
        )

        CfnOutput(
            self,
            "ServiceName",
            value=ecs_service.service_name,
            description="ECS Service Name",
            export_name="TasksApiServiceName",
        )

        CfnOutput(
            self,
            "ClusterName",
            value=cluster.cluster_name,
            description="ECS Cluster Name",
            export_name="TasksApiClusterName",
        )

        CfnOutput(
            self,
            "CodeDeployApplication",
            value=codedeploy_app.application_name,
            description="CodeDeploy Application Name",
            export_name="TasksApiCodeDeployApp",
        )

        CfnOutput(
            self,
            "CodeDeployDeploymentGroup",
            value=deployment_group.deployment_group_name,
            description="CodeDeploy Deployment Group Name",
            export_name="TasksApiDeploymentGroup",
        )

        CfnOutput(
            self,
            "ProductionURL",
            value=f"http://{alb.load_balancer_dns_name}",
            description="Production URL (port 80)",
        )

        CfnOutput(
            self,
            "TestURL",
            value=f"http://{alb.load_balancer_dns_name}:8080",
            description="Test URL (port 8080) - for canary testing",
        )

app = App()
EcsCanaryStack(app, "CanaryTasksApiStack",
env=cdk.Environment(
        account=os.environ.get('CDK_DEFAULT_ACCOUNT'),
        region=os.environ.get('CDK_DEFAULT_REGION')
    ))
app.synth()
