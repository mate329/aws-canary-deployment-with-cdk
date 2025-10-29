from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
import os
import time
import random
import sys

# App version for canary testing
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")

# Error simulation flags (can be toggled via API)
error_mode = {
    "crash": False,          # Causes 500 errors
    "slow": False,           # Causes slow responses (triggers latency alarms)
    "unhealthy": False,      # Causes health check to fail
}

app = FastAPI(
    title="Task Management API",
    description="A simple task management API for canary deployment demo",
    version=APP_VERSION
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory database (for demo purposes)
tasks_db = {}
task_id_counter = 1

# Models
class TaskBase(BaseModel):
    title: str
    description: Optional[str] = None
    completed: bool = False

class TaskCreate(TaskBase):
    pass

class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    completed: Optional[bool] = None

class Task(TaskBase):
    id: int
    created_at: datetime
    updated_at: datetime

# Health check endpoint (critical for canary deployments!)
@app.get("/health")
async def health_check():
    """Health check endpoint for load balancer"""
    # Only simulate errors on versions >= 1.1.0 (to test canary rollback)
    # This way version 1.0.0 stays healthy while 1.1.0+ can be made unhealthy
    simulate_errors = APP_VERSION != "1.0.0"
    
    # Simulate unhealthy state if error mode is enabled AND this is a new version
    if simulate_errors and error_mode.get("unhealthy", False):
        raise HTTPException(status_code=503, detail="Service unhealthy (simulated)")
    
    # Simulate slow response if error mode is enabled AND this is a new version
    if simulate_errors and error_mode.get("slow", False):
        time.sleep(2)  # 2 second delay to trigger latency alarms
    
    return {
        "status": "healthy",
        "version": APP_VERSION,
        "timestamp": datetime.utcnow().isoformat(),
        "error_simulation_enabled": simulate_errors
    }

# Version endpoint (to verify which version is serving traffic)
@app.get("/version")
async def get_version():
    """Get current app version"""
    return {
        "version": APP_VERSION,
        "environment": os.getenv("ENVIRONMENT", "development"),
        "deployment": "ecs"
    }

# CRUD endpoints
@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Task Management API on ECS",
        "version": APP_VERSION,
        "endpoints": {
            "health": "/health",
            "version": "/version",
            "docs": "/docs",
            "tasks": "/tasks",
            "simulate": "/simulate/status (error simulation for testing rollback)"
        }
    }

@app.get("/tasks", response_model=List[Task])
async def list_tasks(completed: Optional[bool] = None):
    """List all tasks, optionally filtered by completion status"""
    tasks = list(tasks_db.values())
    
    if completed is not None:
        tasks = [t for t in tasks if t["completed"] == completed]
    
    return tasks

@app.post("/tasks", response_model=Task, status_code=201)
async def create_task(task: TaskCreate):
    """Create a new task"""
    global task_id_counter
    
    now = datetime.utcnow()
    new_task = {
        "id": task_id_counter,
        "title": task.title,
        "description": task.description,
        "completed": task.completed,
        "created_at": now,
        "updated_at": now
    }
    
    tasks_db[task_id_counter] = new_task
    task_id_counter += 1
    
    return new_task

@app.get("/tasks/{task_id}", response_model=Task)
async def get_task(task_id: int):
    """Get a specific task by ID"""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return tasks_db[task_id]

@app.put("/tasks/{task_id}", response_model=Task)
async def update_task(task_id: int, task_update: TaskUpdate):
    """Update a task"""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    
    task = tasks_db[task_id]
    
    # Update only provided fields
    if task_update.title is not None:
        task["title"] = task_update.title
    if task_update.description is not None:
        task["description"] = task_update.description
    if task_update.completed is not None:
        task["completed"] = task_update.completed
    
    task["updated_at"] = datetime.utcnow()
    
    return task

@app.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: int):
    """Delete a task"""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    
    del tasks_db[task_id]
    return None

# Metrics endpoint for monitoring (useful for canary rollback decisions)
@app.get("/metrics")
async def get_metrics():
    """Get basic app metrics"""
    return {
        "total_tasks": len(tasks_db),
        "completed_tasks": sum(1 for t in tasks_db.values() if t["completed"]),
        "pending_tasks": sum(1 for t in tasks_db.values() if not t["completed"]),
        "version": APP_VERSION
    }

# ========================================
# ERROR SIMULATION ENDPOINTS
# (For testing canary rollback mechanisms)
# ========================================

@app.get("/simulate/status")
async def get_error_simulation_status():
    """Get current error simulation status"""
    simulate_errors = APP_VERSION != "1.0.0"
    return {
        "error_modes": error_mode,
        "version": APP_VERSION,
        "error_simulation_active": simulate_errors,
        "note": "Error simulation only affects versions >= 1.1.0 (not 1.0.0)",
        "description": {
            "crash": "Causes 500 Internal Server Error on /simulate/error",
            "slow": "Adds 2 second delay to all requests (triggers latency alarms)",
            "unhealthy": "Makes /health endpoint return 503 (triggers unhealthy host alarms)"
        }
    }

@app.post("/simulate/crash/{enabled}")
async def toggle_crash_mode(enabled: bool):
    """
    Toggle crash mode - causes 500 errors
    
    Usage: POST /simulate/crash/true or /simulate/crash/false
    """
    error_mode["crash"] = enabled
    return {
        "message": f"Crash mode {'enabled' if enabled else 'disabled'}",
        "error_mode": error_mode
    }

@app.post("/simulate/slow/{enabled}")
async def toggle_slow_mode(enabled: bool):
    """
    Toggle slow response mode - adds 2 second delay to trigger latency alarms
    
    Usage: POST /simulate/slow/true or /simulate/slow/false
    
    NOTE: This only affects versions >= 1.1.0. Version 1.0.0 will remain fast.
    """
    simulate_errors = APP_VERSION != "1.0.0"
    error_mode["slow"] = enabled
    return {
        "message": f"Slow mode {'enabled' if enabled else 'disabled'}",
        "version": APP_VERSION,
        "will_trigger_delays": simulate_errors,
        "warning": "This will add 2s delay to ALL requests including /health on NEW versions only" if simulate_errors else "Error simulation disabled on version 1.0.0",
        "error_mode": error_mode
    }

@app.post("/simulate/unhealthy/{enabled}")
async def toggle_unhealthy_mode(enabled: bool):
    """
    Toggle unhealthy mode - makes health check fail with 503
    
    Usage: POST /simulate/unhealthy/true or /simulate/unhealthy/false
    
    NOTE: This only affects versions >= 1.1.0. Version 1.0.0 will remain healthy.
    """
    simulate_errors = APP_VERSION != "1.0.0"
    error_mode["unhealthy"] = enabled
    return {
        "message": f"Unhealthy mode {'enabled' if enabled else 'disabled'}",
        "version": APP_VERSION,
        "will_trigger_errors": simulate_errors,
        "warning": "This will cause /health to return 503 on NEW versions only, triggering rollback" if simulate_errors else "Error simulation disabled on version 1.0.0",
        "error_mode": error_mode
    }

@app.get("/simulate/error")
async def simulate_error():
    """
    Endpoint that throws errors when crash mode is enabled
    
    Use this to generate 500 errors for testing
    """
    if error_mode.get("crash", False):
        # Randomly crash or slow down
        if random.random() < 0.7:  # 70% chance of crash
            raise HTTPException(status_code=500, detail="Simulated server error")
        else:
            time.sleep(3)  # Slow response
            return {"status": "slow", "message": "Request took 3 seconds"}
    
    return {
        "status": "ok",
        "message": "No errors simulated. Enable crash mode first: POST /simulate/crash/true"
    }

@app.post("/simulate/reset")
async def reset_error_modes():
    """Reset all error simulation modes to disabled"""
    global error_mode
    error_mode = {
        "crash": False,
        "slow": False,
        "unhealthy": False,
    }
    return {
        "message": "All error modes reset",
        "error_mode": error_mode
    }
