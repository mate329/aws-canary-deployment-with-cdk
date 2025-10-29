#!/bin/bash

# API Testing script
# Usage: ./test-api.sh [base-url]

set -e

REGION=${AWS_REGION:-"us-east-1"}

# Get base URL from CDK stack outputs if not provided
if [ -z "$1" ]; then
  BASE_URL=$(aws cloudformation describe-stacks \
    --stack-name CanaryTasksApiStack \
    --query 'Stacks[0].Outputs[?OutputKey==`ProductionURL`].OutputValue' \
    --output text \
    --region $REGION)
  
  if [ -z "$BASE_URL" ]; then
    echo "❌ Error: Could not find base URL. Provide it as argument or deploy the stack first."
    exit 1
  fi
else
  BASE_URL=$1
fi

echo "🧪 Testing API at: $BASE_URL"
echo ""

# Color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Test counter
PASSED=0
FAILED=0

# Helper function to test endpoint
test_endpoint() {
  local method=$1
  local endpoint=$2
  local data=$3
  local expected_status=$4
  local description=$5
  
  echo -e "${YELLOW}Testing:${NC} $description"
  echo -e "  ${method} ${endpoint}"
  
  if [ -z "$data" ]; then
    response=$(curl -s -w "\n%{http_code}" -X $method "${BASE_URL}${endpoint}" \
      -H "Content-Type: application/json")
  else
    response=$(curl -s -w "\n%{http_code}" -X $method "${BASE_URL}${endpoint}" \
      -H "Content-Type: application/json" \
      -d "$data")
  fi
  
  # Split response and status code
  body=$(echo "$response" | head -n -1)
  status=$(echo "$response" | tail -n 1)
  
  if [ "$status" = "$expected_status" ]; then
    echo -e "  ${GREEN}✓ PASSED${NC} (Status: $status)"
    echo "  Response: $(echo $body | jq -c . 2>/dev/null || echo $body)"
    ((PASSED++))
  else
    echo -e "  ${RED}✗ FAILED${NC} (Expected: $expected_status, Got: $status)"
    echo "  Response: $body"
    ((FAILED++))
  fi
  echo ""
}

echo "═══════════════════════════════════════════════════"
echo "  API Health & Version Tests"
echo "═══════════════════════════════════════════════════"
echo ""

test_endpoint "GET" "/" "" "200" "Root endpoint"
test_endpoint "GET" "/health" "" "200" "Health check endpoint"
test_endpoint "GET" "/version" "" "200" "Version endpoint"
test_endpoint "GET" "/metrics" "" "200" "Metrics endpoint"

echo "═══════════════════════════════════════════════════"
echo "  Task CRUD Operations"
echo "═══════════════════════════════════════════════════"
echo ""

test_endpoint "GET" "/tasks" "" "200" "List all tasks (empty)"

test_endpoint "POST" "/tasks" '{"title":"Test Task 1","description":"First test task","completed":false}' "201" "Create task 1"

test_endpoint "POST" "/tasks" '{"title":"Test Task 2","description":"Second test task","completed":true}' "201" "Create task 2"

test_endpoint "GET" "/tasks" "" "200" "List all tasks (should have 2)"

test_endpoint "GET" "/tasks/1" "" "200" "Get specific task (ID 1)"

test_endpoint "PUT" "/tasks/1" '{"completed":true}' "200" "Update task 1"

test_endpoint "GET" "/tasks?completed=true" "" "200" "List completed tasks"

test_endpoint "GET" "/tasks?completed=false" "" "200" "List incomplete tasks"

test_endpoint "DELETE" "/tasks/1" "" "204" "Delete task 1"

test_endpoint "GET" "/tasks/1" "" "404" "Get deleted task (should fail)"

test_endpoint "GET" "/tasks/999" "" "404" "Get non-existent task"

test_endpoint "PUT" "/tasks/999" '{"title":"Updated"}' "404" "Update non-existent task"

test_endpoint "DELETE" "/tasks/999" "" "404" "Delete non-existent task"

echo "═══════════════════════════════════════════════════"
echo "  Load Test (100 requests)"
echo "═══════════════════════════════════════════════════"
echo ""

if command -v hey &> /dev/null; then
  echo "Running load test with 'hey'..."
  hey -n 100 -c 10 -q 1 "${BASE_URL}/health"
  echo ""
else
  echo "⚠️  'hey' not installed. Skipping load test."
  echo "   Install with: brew install hey (macOS) or download from https://github.com/rakyll/hey"
  echo ""
fi

echo "═══════════════════════════════════════════════════"
echo "  Test Summary"
echo "═══════════════════════════════════════════════════"
echo ""
echo -e "${GREEN}Passed: $PASSED${NC}"
echo -e "${RED}Failed: $FAILED${NC}"
echo ""

if [ $FAILED -eq 0 ]; then
  echo -e "${GREEN}✓ All tests passed!${NC}"
  exit 0
else
  echo -e "${RED}✗ Some tests failed!${NC}"
  exit 1
fi
