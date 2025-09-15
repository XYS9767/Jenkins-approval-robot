# -*- coding: utf-8 -*-

import logging
from datetime import datetime
from flask import Blueprint, request, jsonify

from utils import generate_detailed_success_response, generate_error_response

logger = logging.getLogger(__name__)

def create_api_blueprint(config_manager, approval_manager, dingtalk_client, 
                        webhook_handler, permission_manager):
    """创建API路由蓝图"""
    
    api_bp = Blueprint('api', __name__)
    
    @api_bp.route('/health', methods=['GET'])
    def health_check():
        """健康检查接口"""
        return jsonify({
            'status': 'ok', 
            'service': 'jenkins-dingtalk-webhook',
            'version': '2.0.0',
            'features': ['permission_control', 'user_authentication', 'audit_logging']
        })

    @api_bp.route('/jenkins/webhook', methods=['GET'])
    def handle_webhook():
        """处理钉钉回调请求"""
        return webhook_handler.handle_webhook()

    @api_bp.route('/api/permissions/<user_id>', methods=['GET'])
    def get_user_permissions(user_id):
        """获取用户权限信息（管理接口）"""
        try:
            permissions = permission_manager.get_user_permissions(user_id)
            return jsonify({
                'user_id': user_id,
                'permissions': permissions,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/approval/approve', methods=['GET'])
    def handle_approve():
        """处理审批同意"""
        try:
            project = request.args.get('project')
            build = request.args.get('build')
            env = request.args.get('env')
            user = request.args.get('user', 'unknown')
            
            result = approval_manager.handle_approve(project, build, env, user, dingtalk_client)
            
            if result['already_processed']:
                # 已经处理过，显示当前状态
                existing_status = result['status']
                approval_key = result['approval_key']
                action = existing_status['action']
                emoji = '✅' if action == '已同意' else '❌'
                return generate_detailed_success_response(
                    title=f"{emoji} 审批已处理",
                    message=f"此审批已{action}",
                    details=f"""⚠️ 请注意: 您点击的是已失效的审批按钮

🔍 审批ID: {approval_key}
👤 处理人: {existing_status['user']}
⏰ 处理时间: {existing_status['timestamp']}

📋 审批状态: {action}

💡 提示: 请查看钉钉群中的最新状态更新消息，以该消息的审批结果为准。

✨ 感谢您的参与，此次审批流程已完成！"""
                )
            elif result['success']:
                return generate_detailed_success_response(
                    title="✅ 审批成功",
                    message=f"项目 {result['project']} 构建 #{result['build']} 已同意发布到 {result['environment']} 环境",
                    details="构建将继续执行，请关注Jenkins构建状态"
                )
            else:
                return generate_error_response("处理审批失败", 500)
                
        except Exception as e:
            logger.error(f"处理审批同意失败: {e}")
            return generate_error_response("处理审批失败", 500)

    @api_bp.route('/approval/reject', methods=['GET'])
    def handle_reject():
        """处理审批拒绝"""
        try:
            project = request.args.get('project')
            build = request.args.get('build')
            env = request.args.get('env')
            user = request.args.get('user', 'unknown')
            
            result = approval_manager.handle_reject(project, build, env, user, dingtalk_client)
            
            if result['already_processed']:
                # 已经处理过，显示当前状态
                existing_status = result['status']
                approval_key = result['approval_key']
                action = existing_status['action']
                emoji = '✅' if action == '已同意' else '❌'
                return generate_detailed_success_response(
                    title=f"{emoji} 审批已处理",
                    message=f"此审批已{action}",
                    details=f"""⚠️ 请注意: 您点击的是已失效的审批按钮

🔍 审批ID: {approval_key}
👤 处理人: {existing_status['user']}
⏰ 处理时间: {existing_status['timestamp']}

📋 审批状态: {action}

💡 提示: 请查看钉钉群中的最新状态更新消息，以该消息的审批结果为准。

✨ 感谢您的参与，此次审批流程已完成！"""
                )
            elif result['success']:
                return generate_detailed_success_response(
                    title="❌ 审批拒绝",
                    message=f"项目 {result['project']} 构建 #{result['build']} 已拒绝发布到 {result['environment']} 环境",
                    details="构建已停止，如需重新发布请重新触发构建"
                )
            else:
                return generate_error_response("处理审批失败", 500)
                
        except Exception as e:
            logger.error(f"处理审批拒绝失败: {e}")
            return generate_error_response("处理审批失败", 500)

    @api_bp.route('/test/interactive-approval', methods=['POST'])
    def test_interactive_approval():
        """测试发送交互式审批消息"""
        try:
            base_url = "http://192.168.9.134:8769"
            
            success = dingtalk_client.send_interactive_approval(
                job_name="demo-job",
                build_number="123", 
                environment="production",
                approver_name="管理员",
                base_url=base_url,
                approval_status_cache=approval_manager.approval_status_cache
            )
            
            if success:
                return jsonify({'status': 'success', 'message': '交互式审批消息发送成功'})
            else:
                return jsonify({'status': 'error', 'message': '交互式审批消息发送失败'}), 500
                
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/send-approval', methods=['POST'])
    def send_approval_request():
        """Jenkins Pipeline调用：发送审批请求"""
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': '请求体不能为空'}), 400
            
            # 验证必需参数
            required_fields = ['job_name', 'build_number', 'environment', 'approver_name', 'base_url']
            for field in required_fields:
                if not data.get(field):
                    return jsonify({'error': f'缺少必需参数: {field}'}), 400
            
            result = approval_manager.send_approval_request(
                job_name=data['job_name'],
                build_number=data['build_number'],
                environment=data['environment'],
                approver_name=data['approver_name'],
                base_url=data['base_url'],
                dingtalk_client=dingtalk_client
            )
            
            if result['status'] == 'success':
                logger.info(f"Jenkins审批请求发送成功: {data['job_name']}#{data['build_number']} -> {data['environment']}")
                return jsonify(result)
            else:
                return jsonify(result), 500
                
        except Exception as e:
            logger.exception("发送审批请求失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/notify', methods=['POST'])
    def send_notification():
        """Jenkins Pipeline调用：发送通知消息"""
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': '请求体不能为空'}), 400
            
            # 验证必需参数
            required_fields = ['type', 'project', 'build', 'environment', 'message']
            for field in required_fields:
                if not data.get(field):
                    return jsonify({'error': f'缺少必需参数: {field}'}), 400
            
            # 发送钉钉通知
            success = dingtalk_client.send_notification(
                notification_type=data['type'],
                project=data['project'],
                build=data['build'],
                environment=data['environment'],
                message=data['message']
            )
            
            if success:
                return jsonify({
                    'status': 'success',
                    'message': '通知已发送'
                })
            else:
                return jsonify({
                    'status': 'error',
                    'message': '发送通知失败，请检查钉钉配置'
                }), 500
                
        except Exception as e:
            logger.exception("发送通知失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/approvers', methods=['GET'])
    def get_approvers_api():
        """获取可用的审批人列表"""
        try:
            project = request.args.get('project')
            environment = request.args.get('environment')
            
            if project and environment:
                # 获取适合特定项目和环境的审批人
                approvers = config_manager.get_suitable_approvers(project, environment)
            else:
                # 获取所有激活的审批人
                approvers = config_manager.get_active_approvers()
            
            config_status = config_manager.get_config_status()
            
            return jsonify({
                'status': 'success',
                'total': len(approvers),
                'approvers': approvers,
                'filter': {
                    'project': project,
                    'environment': environment
                },
                'last_updated': config_status.get('last_modified'),
                'timestamp': datetime.now().isoformat()
            })
            
        except Exception as e:
            logger.exception("获取审批人列表失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/projects', methods=['GET'])
    def get_projects_api():
        """获取项目和环境配置"""
        try:
            config = config_manager.get_config()
            environments = config.get('environments', {})
            project_rules = config.get('project_rules', {})
            config_status = config_manager.get_config_status()
            
            return jsonify({
                'status': 'success',
                'environments': environments,
                'project_rules': project_rules,
                'last_updated': config_status.get('last_modified'),
                'timestamp': datetime.now().isoformat()
            })
            
        except Exception as e:
            logger.exception("获取项目配置失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/config/reload', methods=['POST'])
    def reload_config():
        """手动重新加载配置文件"""
        try:
            config_manager.load_config_files()
            config_status = config_manager.get_config_status()
            
            return jsonify({
                'status': 'success',
                'message': '配置文件已重新加载',
                'timestamp': datetime.now().isoformat(),
                'config_status': {
                    'config_loaded': bool(config_manager.get_config()),
                    'last_modified': config_status.get('last_modified')
                }
            })
            
        except Exception as e:
            logger.exception("重新加载配置失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/config/status', methods=['GET'])
    def get_config_status():
        """获取配置状态"""
        try:
            config_status = config_manager.get_config_status()
            
            return jsonify({
                'status': 'success',
                'config_file': config_status,
                'timestamp': datetime.now().isoformat()
            })
            
        except Exception as e:
            logger.exception("获取配置状态失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/approval-status', methods=['GET'])
    def get_approval_status():
        """查看当前审批状态"""
        try:
            status = approval_manager.get_approval_status()
            return jsonify({
                'status': 'success',
                **status
            })
        except Exception as e:
            logger.exception("获取审批状态失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/approval-status/<approval_key>', methods=['DELETE'])
    def clear_approval_status(approval_key):
        """清除指定的审批状态"""
        try:
            success = approval_manager.clear_approval_status(approval_key)
            if success:
                return jsonify({
                    'status': 'success',
                    'message': f'审批状态 {approval_key} 已清除'
                })
            else:
                return jsonify({
                    'status': 'not_found',
                    'message': f'审批状态 {approval_key} 不存在'
                }), 404
        except Exception as e:
            logger.exception("清除审批状态失败")
            return jsonify({'error': str(e)}), 500

    @api_bp.route('/api/approval-status', methods=['DELETE'])
    def clear_all_approval_status():
        """清除所有审批状态"""
        try:
            count = approval_manager.clear_all_approval_status()
            return jsonify({
                'status': 'success',
                'message': f'已清除所有审批状态，共 {count} 条记录'
            })
        except Exception as e:
            logger.exception("清除所有审批状态失败")
            return jsonify({'error': str(e)}), 500
    
    return api_bp
