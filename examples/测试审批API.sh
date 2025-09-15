#!/bin/bash

# 测试钉钉审批服务的脚本
DINGTALK_WEBHOOK_URL="http://192.168.9.134:8769"

echo "=== 测试钉钉审批服务 ==="

# 1. 健康检查
echo "1. 健康检查..."
curl -s -w "\nHTTP状态: %{http_code}\n" "${DINGTALK_WEBHOOK_URL}/health"
echo

# 2. 测试审批API（使用正确的参数格式）
echo "2. 测试审批API..."
curl -X POST "${DINGTALK_WEBHOOK_URL}/api/send-approval" \
  -H "Content-Type: application/json" \
  -d '{
    "job_name": "langx-agent",
    "build_number": "test-123",
    "environment": "test",
    "approver_name": "admin",
    "base_url": "http://192.168.9.134:8769",
    "project": "langx-agent",
    "description": "测试审批",
    "image_tag": "test-version",
    "git_branch": "master",
    "operator": "jenkins_test",
    "additional_info": {
      "planned_image": "harbor.example.com/project/langx-agent:test-version",
      "namespace": "hype-group-agent",
      "deployment": "langx-agent",
      "note": "测试审批流程"
    }
  }' \
  -w "\nHTTP状态: %{http_code}\n"

echo
echo "=== 测试完成 ==="
