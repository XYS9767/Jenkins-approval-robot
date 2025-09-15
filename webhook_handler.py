# -*- coding: utf-8 -*-

import os
import requests
import logging
from jenkinsapi.jenkins import Jenkins
from flask import request

from utils import (
    extract_project_from_job, verify_request_timestamp, verify_request_signature,
    handle_build_completed_status, log_approval_action, generate_error_response,
    generate_success_response
)

logger = logging.getLogger(__name__)

class WebhookHandler:
    """Webhook处理器 - 负责处理Jenkins webhook请求"""
    
    def __init__(self, jenkins_config, webhook_auth_token, permission_manager, dingtalk_auth):
        self.jenkins_config = jenkins_config
        self.webhook_auth_token = webhook_auth_token
        self.permission_manager = permission_manager
        self.dingtalk_auth = dingtalk_auth
    
    def handle_webhook(self):
        """处理钉钉回调请求"""
        try:
            # 获取请求参数
            commit_type = request.args.get('type')
            webhook_id = request.args.get('url')
            job_name = request.args.get('jobName')
            build_number = request.args.get('buildNumber')
            environment = request.args.get('env', 'unknown')
            user_id = request.args.get('userId')  # 钉钉用户ID
            timestamp = request.args.get('timestamp')
            signature = request.args.get('signature')
            
            logger.info(f"收到回调请求: type={commit_type}, job={job_name}, build={build_number}, user={user_id}, env={environment}")
            
            # 参数验证
            if not all([commit_type, webhook_id, job_name, build_number, user_id]):
                return generate_error_response("参数错误：缺少必需参数", 400)
            
            # 验证请求时间戳（防重放攻击）
            if timestamp and not verify_request_timestamp(int(timestamp)):
                return generate_error_response("请求已过期", 403)
            
            # 验证请求签名（可选的额外安全措施）
            if signature and not verify_request_signature(user_id, timestamp, signature, self.webhook_auth_token):
                return generate_error_response("签名验证失败", 403)
            
            # 检查构建状态
            build_status = self.get_build_status(job_name, build_number)
            if build_status in ['ABORTED', 'FAILURE', 'SUCCESS', 'UNSTABLE']:
                return handle_build_completed_status(build_status)
            
            # **权限验证 - 核心功能**
            permission_result = self.verify_user_permission(user_id, job_name, environment, commit_type)
            if not permission_result['allowed']:
                # 记录未授权操作
                log_approval_action(user_id, commit_type, job_name, build_number, 'PERMISSION_DENIED', 
                                  request.remote_addr, request.headers.get('User-Agent', 'Unknown'),
                                  permission_result['reason'], self.permission_manager)
                return generate_error_response(permission_result['message'], 403)
            
            # 权限验证通过，调用Jenkins webhook
            webhook_result = self.call_jenkins_webhook(webhook_id, commit_type)
            
            # 记录审批操作
            log_approval_action(user_id, commit_type, job_name, build_number, 
                              'SUCCESS' if webhook_result else 'FAILED', request.remote_addr,
                              request.headers.get('User-Agent', 'Unknown'), None, self.permission_manager)
            
            # 返回响应
            if commit_type == 'confirm':
                if webhook_result:
                    return generate_success_response("✅ 审批通过，任务继续执行")
                else:
                    return generate_error_response("调用Jenkins失败，请重试", 500)
            else:  # cancel
                if webhook_result:
                    return generate_success_response("❌ 审批拒绝，任务已取消")
                else:
                    return generate_error_response("调用Jenkins失败，请重试", 500)
                    
        except Exception as e:
            logger.exception("处理webhook请求时发生错误")
            return generate_error_response(f"系统错误: {str(e)}", 500)

    def verify_user_permission(self, user_id, job_name, environment, action):
        """验证用户权限"""
        try:
            # 从钉钉获取用户信息
            user_info = self.dingtalk_auth.get_user_info(user_id)
            if not user_info:
                return {
                    'allowed': False,
                    'reason': 'USER_NOT_FOUND',
                    'message': '❌ 无法获取用户信息，请确认钉钉账号有效'
                }
            
            # 检查用户权限
            has_permission = self.permission_manager.check_permission(
                user_id=user_id,
                project=extract_project_from_job(job_name),
                environment=environment,
                action=action
            )
            
            if not has_permission:
                user_name = user_info.get('name', user_id)
                return {
                    'allowed': False,
                    'reason': 'INSUFFICIENT_PERMISSION',
                    'message': f'❌ {user_name}，您没有权限审批 {environment} 环境的部署'
                }
            
            return {
                'allowed': True,
                'reason': 'PERMISSION_GRANTED',
                'message': '权限验证通过'
            }
            
        except Exception as e:
            logger.exception(f"权限验证失败: {e}")
            return {
                'allowed': False,
                'reason': 'PERMISSION_CHECK_ERROR',
                'message': f'❌ 权限验证失败: {str(e)}'
            }

    def get_build_status(self, job_name, build_number):
        """获取Jenkins构建状态"""
        try:
            jenkins = Jenkins(
                self.jenkins_config['url'], 
                username=self.jenkins_config['username'], 
                password=self.jenkins_config['password']
            )
            
            job = jenkins.get_job(job_name)
            build = job.get_build(int(build_number))
            status = build.get_status()
            
            logger.info(f'Job "{job_name}" build {build_number} status: {status}')
            return status
            
        except Exception as e:
            logger.exception("获取构建状态失败")
            return None

    def call_jenkins_webhook(self, webhook_id, commit_type):
        """调用Jenkins webhook"""
        try:
            url = f"{self.jenkins_config['url']}/webhook-step/{webhook_id}"
            data = {'type': commit_type}
            headers = {
                'Authorization': self.webhook_auth_token,
                'Content-Type': 'application/json'
            }
            
            response = requests.post(url, json=data, headers=headers, timeout=10)
            response.raise_for_status()
            
            logger.info(f"成功调用webhook: {url}, response: {response.status_code}")
            return response.status_code == 200
            
        except Exception as e:
            logger.exception("调用Jenkins webhook失败")
            return False
