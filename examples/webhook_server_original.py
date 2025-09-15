# -*- coding: utf-8 -*-

from flask import Flask, request, jsonify
from jenkinsapi.jenkins import Jenkins
import requests
import logging
import json
import os
import hashlib
import time
import threading
from datetime import datetime, timezone
from dotenv import load_dotenv
from permission_manager import PermissionManager
from dingtalk_auth import DingTalkAuth
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# 加载环境变量
load_dotenv()

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Jenkins配置
JENKINS_CONFIG = {
    'url': os.getenv('JENKINS_URL', 'http://localhost:8080'),
    'username': os.getenv('JENKINS_USERNAME', 'admin'),
    'password': os.getenv('JENKINS_PASSWORD', '123456')
}

# 钉钉配置
DINGTALK_CONFIG = {
    'app_key': os.getenv('DINGTALK_APP_KEY'),
    'app_secret': os.getenv('DINGTALK_APP_SECRET'),
    'corp_id': os.getenv('DINGTALK_CORP_ID')
}

# Webhook认证Token
WEBHOOK_AUTH_TOKEN = os.getenv('WEBHOOK_AUTH_TOKEN', '123456')

# 配置文件路径
CONFIG_DIR = os.path.join(os.path.dirname(__file__), 'config')
APPROVERS_CONFIG_FILE = os.path.join(CONFIG_DIR, 'approvers.json')

# 配置缓存和锁
config_cache = {
    'config': {},
    'last_modified': {}
}
config_lock = threading.RLock()

# 初始化权限管理器和钉钉认证
permission_manager = PermissionManager()
dingtalk_auth = DingTalkAuth(
    app_key=DINGTALK_CONFIG['app_key'],
    app_secret=DINGTALK_CONFIG['app_secret']
)

# 审批状态缓存 - 避免重复审批
approval_status_cache = {}

# 配置文件监控类
class ConfigFileHandler(FileSystemEventHandler):
    """监控配置文件变化并自动重新加载"""
    
    def on_modified(self, event):
        if event.is_directory:
            return
            
        file_path = event.src_path
        if file_path.endswith('.json') and 'approvers.json' in file_path:
            logger.info(f"检测到配置文件变化: {file_path}")
            time.sleep(0.5)  # 等待文件写入完成
            load_config_files()

def load_config_files():
    """加载配置文件"""
    global config_cache
    
    with config_lock:
        try:
            # 加载合并后的配置文件
            if os.path.exists(APPROVERS_CONFIG_FILE):
                with open(APPROVERS_CONFIG_FILE, 'r', encoding='utf-8') as f:
                    config_cache['config'] = json.load(f)
                    config_cache['last_modified']['config'] = os.path.getmtime(APPROVERS_CONFIG_FILE)
                    logger.info("配置文件已加载")
            else:
                logger.warning(f"配置文件不存在: {APPROVERS_CONFIG_FILE}")
                    
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")

def get_approvers():
    """获取审批人列表"""
    with config_lock:
        config = config_cache.get('config', {})
        return config.get('approvers', [])

def get_active_approvers():
    """获取激活状态的审批人"""
    return [approver for approver in get_approvers() if approver.get('active', True)]

def get_approver_by_id(approver_id):
    """根据ID获取审批人信息"""
    for approver in get_approvers():
        if approver.get('id') == approver_id:
            return approver
    return None

def get_approver_by_dingtalk_id(dingtalk_id):
    """根据钉钉ID获取审批人信息"""
    for approver in get_approvers():
        if approver.get('dingtalk_id') == dingtalk_id:
            return approver
    return None

def get_project_preferred_approvers(project_name, environment):
    """获取项目环境的首选审批人"""
    with config_lock:
        config = config_cache.get('config', {})
        project_rules = config.get('project_rules', {})
        if project_name in project_rules:
            return project_rules[project_name].get(environment, [])
        return []

def get_environment_config(env_name):
    """获取环境配置"""
    with config_lock:
        config = config_cache.get('config', {})
        return config.get('environments', {}).get(env_name)

def get_suitable_approvers(project_name, environment):
    """根据项目和环境获取合适的审批人"""
    suitable_approvers = []
    
    # 获取项目的首选审批人
    preferred_approvers = get_project_preferred_approvers(project_name, environment)
    
    for approver in get_active_approvers():
        # 检查权限
        permissions = approver.get('permissions', {})
        allowed_envs = permissions.get('environments', [])
        allowed_projects = permissions.get('projects', [])
        
        # 检查环境权限
        if environment not in allowed_envs:
            continue
            
        # 检查项目权限（* 表示所有项目）
        if '*' not in allowed_projects and project_name not in allowed_projects:
            continue
            
        # 标记是否为首选审批人
        approver_copy = approver.copy()
        approver_copy['is_preferred'] = approver.get('id') in preferred_approvers
        suitable_approvers.append(approver_copy)
    
    # 首选审批人排在前面
    suitable_approvers.sort(key=lambda x: (not x.get('is_preferred', False), x.get('name', '')))
    
    return suitable_approvers

def start_config_monitor():
    """启动配置文件监控"""
    if not os.path.exists(CONFIG_DIR):
        os.makedirs(CONFIG_DIR)
        logger.info(f"创建配置目录: {CONFIG_DIR}")
    
    # 初始加载配置
    load_config_files()
    
    # 启动文件监控
    event_handler = ConfigFileHandler()
    observer = Observer()
    observer.schedule(event_handler, CONFIG_DIR, recursive=False)
    observer.start()
    logger.info("配置文件监控已启动")
    
    return observer

@app.route('/jenkins/webhook', methods=['GET'])
def handle_webhook():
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
        if signature and not verify_request_signature(user_id, timestamp, signature):
            return generate_error_response("签名验证失败", 403)
        
        # 检查构建状态
        build_status = get_build_status(job_name, build_number)
        if build_status in ['ABORTED', 'FAILURE', 'SUCCESS', 'UNSTABLE']:
            return handle_build_completed_status(build_status)
        
        # **权限验证 - 核心功能**
        permission_result = verify_user_permission(user_id, job_name, environment, commit_type)
        if not permission_result['allowed']:
            # 记录未授权操作
            log_approval_action(user_id, commit_type, job_name, build_number, 'PERMISSION_DENIED', 
                              request.remote_addr, permission_result['reason'])
            return generate_error_response(permission_result['message'], 403)
        
        # 权限验证通过，调用Jenkins webhook
        webhook_result = call_jenkins_webhook(webhook_id, commit_type)
        
        # 记录审批操作
        log_approval_action(user_id, commit_type, job_name, build_number, 
                          'SUCCESS' if webhook_result else 'FAILED', request.remote_addr)
        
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

def verify_user_permission(user_id, job_name, environment, action):
    """验证用户权限"""
    try:
        # 从钉钉获取用户信息
        user_info = dingtalk_auth.get_user_info(user_id)
        if not user_info:
            return {
                'allowed': False,
                'reason': 'USER_NOT_FOUND',
                'message': '❌ 无法获取用户信息，请确认钉钉账号有效'
            }
        
        # 检查用户权限
        has_permission = permission_manager.check_permission(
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

def extract_project_from_job(job_name):
    """从Jenkins Job名称提取项目名称"""
    # 可以根据你的命名规范来实现
    # 例如：web-frontend-deploy -> web-frontend
    parts = job_name.split('-')
    if len(parts) >= 2:
        return '-'.join(parts[:-1])  # 去掉最后一个部分（通常是deploy）
    return job_name

def verify_request_timestamp(timestamp, tolerance=300):
    """验证请求时间戳（5分钟容差）"""
    current_time = int(time.time())
    return abs(current_time - timestamp) <= tolerance

def verify_request_signature(user_id, timestamp, signature):
    """验证请求签名"""
    secret_key = os.getenv('SIGNATURE_SECRET_KEY', WEBHOOK_AUTH_TOKEN)
    expected_signature = generate_secure_token(user_id, timestamp, secret_key)
    return signature == expected_signature

def generate_secure_token(user_id, timestamp, secret_key):
    """生成安全令牌"""
    data = f"{user_id}:{timestamp}:{secret_key}"
    return hashlib.sha256(data.encode()).hexdigest()

def get_build_status(job_name, build_number):
    """获取Jenkins构建状态"""
    try:
        jenkins = Jenkins(
            JENKINS_CONFIG['url'], 
            username=JENKINS_CONFIG['username'], 
            password=JENKINS_CONFIG['password']
        )
        
        job = jenkins.get_job(job_name)
        build = job.get_build(int(build_number))
        status = build.get_status()
        
        logger.info(f'Job "{job_name}" build {build_number} status: {status}')
        return status
        
    except Exception as e:
        logger.exception("获取构建状态失败")
        return None

def call_jenkins_webhook(webhook_id, commit_type):
    """调用Jenkins webhook"""
    try:
        url = f"{JENKINS_CONFIG['url']}/webhook-step/{webhook_id}"
        data = {'type': commit_type}
        headers = {
            'Authorization': WEBHOOK_AUTH_TOKEN,
            'Content-Type': 'application/json'
        }
        
        response = requests.post(url, json=data, headers=headers, timeout=10)
        response.raise_for_status()
        
        logger.info(f"成功调用webhook: {url}, response: {response.status_code}")
        return response.status_code == 200
        
    except Exception as e:
        logger.exception("调用Jenkins webhook失败")
        return False

def handle_build_completed_status(status):
    """处理已完成的构建状态"""
    status_messages = {
        'ABORTED': ("任务已中止，请重新构建", "orange"),
        'FAILURE': ("任务构建失败，请勿重复点击", "red"),
        'SUCCESS': ("任务已完成，请勿重复点击", "blue"),
        'UNSTABLE': ("任务已完成（不稳定），请勿重复点击", "blue")
    }
    
    message, color = status_messages.get(status, ("未知状态", "gray"))
    return generate_response(message, color)

def log_approval_action(user_id, action, job_name, build_number, result, ip_address, reason=None):
    """记录审批操作日志"""
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "user_id": user_id,
        "action": action,
        "job_name": job_name,
        "build_number": build_number,
        "result": result,
        "reason": reason,
        "ip_address": ip_address,
        "user_agent": request.headers.get('User-Agent', 'Unknown')
    }
    
    logger.info(f"Approval action: {json.dumps(log_entry, ensure_ascii=False)}")
    
    # 可以扩展为写入数据库
    try:
        permission_manager.save_approval_log(log_entry)
    except Exception as e:
        logger.error(f"保存审批日志失败: {e}")

def generate_success_response(message):
    """生成成功响应"""
    return generate_response(message, "green")

def generate_error_response(message, status_code=400):
    """生成错误响应"""
    colors = {400: "orange", 403: "red", 500: "red"}
    color = colors.get(status_code, "red")
    return generate_response(message, color), status_code

def generate_response(message, color):
    """生成HTML响应"""
    return f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <title>审批结果</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{
                margin: 0;
                padding: 20px;
                min-height: 100vh;
                display: flex;
                justify-content: center;
                align-items: center;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            }}
            .container {{
                background: white;
                padding: 40px;
                border-radius: 12px;
                box-shadow: 0 10px 30px rgba(0,0,0,0.2);
                text-align: center;
                max-width: 400px;
                width: 100%;
            }}
            h1 {{
                font-size: 1.5em;
                color: {color};
                margin: 0;
                line-height: 1.4;
            }}
            .timestamp {{
                font-size: 0.9em;
                color: #666;
                margin-top: 20px;
            }}
        </style>
    </head>
    <body>
        <div class="container">
        <h1>{message}</h1>
            <div class="timestamp">
                {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
            </div>
        </div>
    </body>
    </html>
    """

@app.route('/health', methods=['GET'])
def health_check():
    """健康检查接口"""
    return jsonify({
        'status': 'ok', 
        'service': 'jenkins-dingtalk-webhook',
        'version': '2.0.0',
        'features': ['permission_control', 'user_authentication', 'audit_logging']
    })

@app.route('/api/permissions/<user_id>', methods=['GET'])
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

@app.route('/approval/approve', methods=['GET'])
def handle_approve():
    """处理审批同意"""
    try:
        project = request.args.get('project')
        build = request.args.get('build')
        env = request.args.get('env')
        user = request.args.get('user', 'unknown')
        
        # 生成审批唯一标识
        approval_key = f"{project}-{build}-{env}"
        
        # 检查是否已经处理过
        if approval_key in approval_status_cache:
            existing_status = approval_status_cache[approval_key]
            if existing_status['action'] != '等待审批':
                # 已经处理过，显示当前状态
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
        
        logger.info(f"收到审批同意: 项目={project}, 构建={build}, 环境={env}, 用户={user}")
        
        # 记录审批状态
        approval_status_cache[approval_key] = {
            'action': '已同意',
            'user': user,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        # 发送状态更新消息到钉钉群
        send_approval_status_update(project, build, env, '已同意', user)
        
        # 这里可以调用Jenkins API继续构建
        # 或者更新构建状态
        
        return generate_detailed_success_response(
            title="✅ 审批成功",
            message=f"项目 {project} 构建 #{build} 已同意发布到 {env} 环境",
            details="构建将继续执行，请关注Jenkins构建状态"
        )
        
    except Exception as e:
        logger.error(f"处理审批同意失败: {e}")
        return generate_error_response("处理审批失败", 500)

@app.route('/approval/reject', methods=['GET'])
def handle_reject():
    """处理审批拒绝"""
    try:
        project = request.args.get('project')
        build = request.args.get('build')
        env = request.args.get('env')
        user = request.args.get('user', 'unknown')
        
        # 生成审批唯一标识
        approval_key = f"{project}-{build}-{env}"
        
        # 检查是否已经处理过
        if approval_key in approval_status_cache:
            existing_status = approval_status_cache[approval_key]
            if existing_status['action'] != '等待审批':
                # 已经处理过，显示当前状态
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
        
        logger.info(f"收到审批拒绝: 项目={project}, 构建={build}, 环境={env}, 用户={user}")
        
        # 记录审批状态
        approval_status_cache[approval_key] = {
            'action': '已拒绝',
            'user': user,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        # 发送状态更新消息到钉钉群
        send_approval_status_update(project, build, env, '已拒绝', user)
        
        # 这里可以调用Jenkins API停止构建
        # 或者更新构建状态
        
        return generate_detailed_success_response(
            title="❌ 审批拒绝",
            message=f"项目 {project} 构建 #{build} 已拒绝发布到 {env} 环境",
            details="构建已停止，如需重新发布请重新触发构建"
        )
        
    except Exception as e:
        logger.error(f"处理审批拒绝失败: {e}")
        return generate_error_response("处理审批失败", 500)

@app.route('/test/interactive-approval', methods=['POST'])
def test_interactive_approval():
    """测试发送交互式审批消息"""
    try:
        base_url = "http://192.168.9.134:8769"
        
        success = send_dingtalk_interactive_approval(
            job_name="demo-job",
            build_number="123", 
            environment="production",
            approver_name="管理员",
            base_url=base_url
        )
        
        if success:
            return jsonify({'status': 'success', 'message': '交互式审批消息发送成功'})
        else:
            return jsonify({'status': 'error', 'message': '交互式审批消息发送失败'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/send-approval', methods=['POST'])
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
        
        # 发送钉钉审批消息
        success = send_dingtalk_interactive_approval(
            job_name=data['job_name'],
            build_number=data['build_number'],
            environment=data['environment'],
            approver_name=data['approver_name'],
            base_url=data['base_url']
        )
        
        if success:
            logger.info(f"Jenkins审批请求发送成功: {data['job_name']}#{data['build_number']} -> {data['environment']}")
            return jsonify({
                'status': 'success',
                'message': '审批请求已发送',
                'data': {
                    'job_name': data['job_name'],
                    'build_number': data['build_number'],
                    'environment': data['environment'],
                    'approver': data['approver_name']
                }
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '发送审批请求失败，请检查钉钉配置'
            }), 500
            
    except Exception as e:
        logger.exception("发送审批请求失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/notify', methods=['POST'])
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
        success = send_dingtalk_notification(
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

@app.route('/api/approvers', methods=['GET'])
def get_approvers_api():
    """获取可用的审批人列表"""
    try:
        project = request.args.get('project')
        environment = request.args.get('environment')
        
        if project and environment:
            # 获取适合特定项目和环境的审批人
            approvers = get_suitable_approvers(project, environment)
        else:
            # 获取所有激活的审批人
            approvers = get_active_approvers()
        
        return jsonify({
            'status': 'success',
            'total': len(approvers),
            'approvers': approvers,
            'filter': {
                'project': project,
                'environment': environment
            },
            'last_updated': config_cache.get('last_modified', {}).get('config'),
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        logger.exception("获取审批人列表失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/projects', methods=['GET'])
def get_projects_api():
    """获取项目和环境配置"""
    try:
        with config_lock:
            config = config_cache.get('config', {})
            environments = config.get('environments', {})
            project_rules = config.get('project_rules', {})
        
        return jsonify({
            'status': 'success',
            'environments': environments,
            'project_rules': project_rules,
            'last_updated': config_cache.get('last_modified', {}).get('config'),
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        logger.exception("获取项目配置失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/config/reload', methods=['POST'])
def reload_config():
    """手动重新加载配置文件"""
    try:
        load_config_files()
        return jsonify({
            'status': 'success',
            'message': '配置文件已重新加载',
            'timestamp': datetime.now().isoformat(),
            'config_status': {
                'config_loaded': bool(config_cache.get('config')),
                'last_modified': config_cache.get('last_modified', {})
            }
        })
        
    except Exception as e:
        logger.exception("重新加载配置失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/config/status', methods=['GET'])
def get_config_status():
    """获取配置状态"""
    try:
        with config_lock:
            config = config_cache.get('config', {})
            approvers_count = len(config.get('approvers', []))
            active_approvers_count = len(get_active_approvers())
            environments_count = len(config.get('environments', {}))
            project_rules_count = len(config.get('project_rules', {}))
            
        return jsonify({
            'status': 'success',
            'config_file': {
                'path': APPROVERS_CONFIG_FILE,
                'exists': os.path.exists(APPROVERS_CONFIG_FILE),
                'last_modified': config_cache.get('last_modified', {}).get('config'),
                'total_approvers': approvers_count,
                'active_approvers': active_approvers_count,
                'environments': environments_count,
                'project_rules': project_rules_count
            },
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        logger.exception("获取配置状态失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/approval-status', methods=['GET'])
def get_approval_status():
    """查看当前审批状态"""
    try:
        # 清理过期记录
        cleanup_expired_approvals()
        
        return jsonify({
            'status': 'success',
            'total_approvals': len(approval_status_cache),
            'approvals': approval_status_cache,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.exception("获取审批状态失败")
        return jsonify({'error': str(e)}), 500

@app.route('/api/approval-status/<approval_key>', methods=['DELETE'])
def clear_approval_status(approval_key):
    """清除指定的审批状态"""
    try:
        if approval_key in approval_status_cache:
            del approval_status_cache[approval_key]
            logger.info(f"已清除审批状态: {approval_key}")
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

@app.route('/api/approval-status', methods=['DELETE'])
def clear_all_approval_status():
    """清除所有审批状态"""
    try:
        count = len(approval_status_cache)
        approval_status_cache.clear()
        logger.info(f"已清除所有审批状态，共 {count} 条记录")
        return jsonify({
            'status': 'success',
            'message': f'已清除所有审批状态，共 {count} 条记录'
        })
    except Exception as e:
        logger.exception("清除所有审批状态失败")
        return jsonify({'error': str(e)}), 500

def cleanup_expired_approvals(max_age_hours=1):
    """清理过期的审批记录"""
    try:
        current_time = time.time()
        max_age_seconds = max_age_hours * 3600
        
        expired_keys = []
        for key, status in approval_status_cache.items():
            # 如果记录超过指定时间，标记为过期
            if 'created_at' in status:
                age = current_time - status['created_at']
                if age > max_age_seconds:
                    expired_keys.append(key)
        
        # 删除过期记录
        for key in expired_keys:
            del approval_status_cache[key]
            logger.info(f"清理过期审批记录: {key}")
        
        if expired_keys:
            logger.info(f"共清理 {len(expired_keys)} 条过期审批记录")
            
    except Exception as e:
        logger.error(f"清理过期审批记录失败: {e}")

def generate_detailed_success_response(title, message, details=""):
    """生成详细的成功响应页面"""
    return f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <title>{title}</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{
                margin: 0;
                padding: 20px;
                min-height: 100vh;
                display: flex;
                justify-content: center;
                align-items: center;
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            }}
            .container {{
                background: white;
                padding: 40px;
                border-radius: 16px;
                box-shadow: 0 20px 60px rgba(0,0,0,0.15);
                text-align: center;
                max-width: 480px;
                width: 100%;
                animation: slideUp 0.3s ease-out;
            }}
            @keyframes slideUp {{
                from {{ transform: translateY(20px); opacity: 0; }}
                to {{ transform: translateY(0); opacity: 1; }}
            }}
            h1 {{
                font-size: 1.8em;
                color: #52c41a;
                margin: 0 0 20px 0;
                line-height: 1.4;
                text-shadow: 0 1px 2px rgba(0,0,0,0.1);
            }}
            .message {{
                font-size: 1.2em;
                color: #333;
                margin-bottom: 20px;
                font-weight: 500;
                line-height: 1.5;
            }}
            .details {{
                font-size: 0.95em;
                color: #555;
                background: linear-gradient(145deg, #f8f9fa, #e9ecef);
                padding: 20px;
                border-radius: 12px;
                margin: 20px 0;
                text-align: left;
                white-space: pre-line;
                border: 1px solid #dee2e6;
                line-height: 1.6;
            }}
            .timestamp {{
                font-size: 0.9em;
                color: #999;
                margin-top: 25px;
                border-top: 1px solid #eee;
                padding-top: 15px;
                display: flex;
                justify-content: space-between;
                align-items: center;
            }}
            .close-btn {{
                background: #667eea;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 6px;
                cursor: pointer;
                font-size: 0.85em;
                transition: background 0.2s;
            }}
            .close-btn:hover {{
                background: #5a6fd8;
            }}
        </style>
        <script>
            function closeWindow() {{
                window.close();
            }}
            // 5秒后自动添加关闭提示
            setTimeout(function() {{
                document.getElementById('closeHint').style.display = 'block';
            }}, 5000);
        </script>
    </head>
    <body>
        <div class="container">
            <h1>{title}</h1>
            <div class="message">{message}</div>
            <div class="details">{details}</div>
            <div class="timestamp">
                <span>处理时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</span>
                <button class="close-btn" onclick="closeWindow()">🔒 关闭</button>
            </div>
            <div id="closeHint" style="display:none; margin-top:15px; color:#999; font-size:0.8em;">
                💡 你可以安全地关闭此页面
            </div>
        </div>
    </body>
    </html>
    """

def send_dingtalk_interactive_approval(job_name, build_number, environment, approver_name, base_url):
    """发送钉钉交互式审批消息"""
    robot_token = os.getenv('DINGTALK_ROBOT_TOKEN')
    if not robot_token:
        logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过钉钉消息发送")
        return False
    
    # 生成审批唯一标识
    approval_key = f"{job_name}-{build_number}-{environment}"
    
    # 清理过期的审批记录（超过1小时）
    cleanup_expired_approvals()
    
    # 检查是否已有相同的审批在进行中
    if approval_key in approval_status_cache:
        logger.warning(f"审批 {approval_key} 已存在，跳过重复发送")
        return False
    
    # 标记审批开始
    approval_status_cache[approval_key] = {
        'action': '等待审批',
        'user': approver_name,
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'created_at': time.time()
    }
    
    url = f"https://oapi.dingtalk.com/robot/send?access_token={robot_token}"
    
    # 构建审批链接
    approve_url = f"{base_url}/approval/approve?project={job_name}&build={build_number}&env={environment}&user=DINGTALK_USER"
    reject_url = f"{base_url}/approval/reject?project={job_name}&build={build_number}&env={environment}&user=DINGTALK_USER"
    
    # 创建交互式卡片消息 - 包含关键词"确认发布"
    payload = {
        "msgtype": "actionCard",
        "actionCard": {
            "title": f"🚀 Jenkins构建审批 - {job_name}",
            "text": f"""### 📋 构建信息
- **项目名称**: {job_name}
- **构建编号**: #{build_number}
- **目标环境**: {environment}
- **审批人**: @{approver_name}
- **发起时间**: {datetime.now().strftime('%H:%M:%S')}

### ⚡ 确认发布此次构建到{environment}环境？
> 请仔细确认构建信息无误后点击下方按钮进行审批

⏰ **注意**: 请在5分钟内完成审批，超时将自动拒绝

📋 **审批ID**: `{approval_key}`

---

### 🔔 **重要说明**
> ⚠️ **审批完成后，下方按钮将失效但仍可见**
> 
> ✅ **请以后续状态更新消息的结果为准**
> 
> 📱 **一次审批即生效，请勿重复点击**""",
            "btns": [
                {
                    "title": "✅ 同意发布",
                    "actionURL": approve_url
                },
                {
                    "title": "❌ 拒绝发布", 
                    "actionURL": reject_url
                }
            ],
            "btnOrientation": "0"
        }
    }
    
    try:
        response = requests.post(url, json=payload, timeout=10)
        result = response.json()
        
        if result.get('errcode') == 0:
            logger.info(f"钉钉交互式审批消息发送成功: {approval_key}")
            return True
        else:
            logger.error(f"钉钉消息发送失败: {result}")
            # 发送失败时清理缓存
            if approval_key in approval_status_cache:
                del approval_status_cache[approval_key]
            return False
            
    except Exception as e:
        logger.error(f"发送钉钉消息异常: {e}")
        # 发送失败时清理缓存
        if approval_key in approval_status_cache:
            del approval_status_cache[approval_key]
        return False

def send_dingtalk_notification(notification_type, project, build, environment, message):
    """发送钉钉通知消息"""
    robot_token = os.getenv('DINGTALK_ROBOT_TOKEN')
    if not robot_token:
        logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过钉钉通知发送")
        return False

    url = f"https://oapi.dingtalk.com/robot/send?access_token={robot_token}"
    
    # 根据通知类型设置不同的样式
    type_config = {
        'success': {
            'color': 'green',
            'emoji': '✅',
            'title': '部署成功通知'
        },
        'failure': {
            'color': 'red', 
            'emoji': '❌',
            'title': '部署失败通知'
        },
        'warning': {
            'color': 'orange',
            'emoji': '⚠️', 
            'title': '部署警告通知'
        }
    }
    
    config = type_config.get(notification_type, type_config['success'])
    
    # 创建Markdown格式的通知消息
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "title": f"{config['emoji']} {config['title']}",
            "text": f"""# {config['emoji']} {config['title']}

### 📋 部署信息
- **项目名称**: {project}
- **构建编号**: #{build}
- **目标环境**: {environment}
- **执行时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

### 📝 详细信息
{message}

---
> 💡 Jenkins自动部署系统"""
        }
    }
    
    try:
        response = requests.post(url, json=payload, timeout=10)
        result = response.json()
        
        if result.get('errcode') == 0:
            logger.info(f"钉钉通知发送成功: {notification_type}")
            return True
        else:
            logger.error(f"钉钉通知发送失败: {result}")
            return False
            
    except Exception as e:
        logger.error(f"发送钉钉通知异常: {e}")
        return False

def send_approval_status_update(project, build, environment, action, user):
    """发送审批状态更新消息到钉钉群"""
    robot_token = os.getenv('DINGTALK_ROBOT_TOKEN')
    if not robot_token:
        logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过状态更新消息发送")
        return False
    
    url = f"https://oapi.dingtalk.com/robot/send?access_token={robot_token}"
    
    # 根据审批动作设置不同样式
    if action == '已同意':
        emoji = '✅'
        color = '#52c41a'
        status_text = '审批通过'
        action_emoji = '🚀'
        next_step = '构建将继续执行，请关注Jenkins状态'
    else:  # 已拒绝
        emoji = '❌'
        color = '#ff4d4f'
        status_text = '审批拒绝'
        action_emoji = '🛑'
        next_step = '构建已停止，请检查相关问题'
    
    # 发送看起来完全一样的审批消息，但按钮状态为已处理 - 模拟A区"变化"
    payload = {
        "msgtype": "actionCard",
        "actionCard": {
            "title": f"🚀 Jenkins构建审批 - {project} (✅已处理)",
            "text": f"""### 📋 构建信息
- **项目名称**: {project}
- **构建编号**: #{build}
- **目标环境**: {environment}
- **审批人**: @{user}
- **发起时间**: {datetime.now().strftime('%H:%M:%S')}

### ⚡ 确认发布此次构建到{environment}环境？
> ✅ **审批已完成**: {emoji} **{action}** - 由 **{user}** 处理

⏰ **处理时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

📋 **审批ID**: `{project}-{build}-{environment}`

---

### 🔔 **重要说明**
> {emoji} **审批结果: {action}** {action_emoji}
> 
> 🔒 **审批流程已完成，下方按钮为最终状态**
> 
> 📱 **{next_step}**""",
            "btns": [
                {
                    "title": f"✅ 已{action}" if action == '已同意' else f"❌ 已{action}",
                    "actionURL": f"data:text/html,<html><head><meta charset='utf-8'></head><body style='background:#f0f2f5;padding:50px;text-align:center;font-family:Arial'><div style='background:white;padding:40px;border-radius:10px;box-shadow:0 4px 12px rgba(0,0,0,0.15)'><h1 style='color:{color};margin-bottom:20px'>{emoji} 审批{action}</h1><p style='font-size:18px;color:#333;margin-bottom:30px'>✅ 审批流程已完成</p><div style='background:{color};color:white;padding:15px;border-radius:5px;font-weight:bold'>{action}</div><p style='margin-top:20px;color:#666'>👤 处理人: {user}</p><p style='color:#666'>⏰ 处理时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p><p style='color:#666'>🎯 结果: {next_step}</p></div></body></html>"
                },
                {
                    "title": f"❌ 已{('拒绝' if action == '已同意' else '同意')}" if action == '已同意' else f"✅ 已{('同意' if action == '已拒绝' else '拒绝')}",
                    "actionURL": f"data:text/html,<html><head><meta charset='utf-8'></head><body style='background:#f0f2f5;padding:50px;text-align:center;font-family:Arial'><div style='background:white;padding:40px;border-radius:10px;box-shadow:0 4px 12px rgba(0,0,0,0.15)'><h1 style='color:#999;margin-bottom:20px'>🚫 此选项未被选择</h1><p style='font-size:18px;color:#333;margin-bottom:30px'>实际审批结果: {action}</p><div style='background:#999;color:white;padding:15px;border-radius:5px;font-weight:bold'>未选择的选项</div></div></body></html>"
                }
            ],
            "btnOrientation": "0"
        }
    }
    
    try:
        response = requests.post(url, json=payload, timeout=10)
        result = response.json()
        
        if result.get('errcode') == 0:
            logger.info(f"审批状态更新消息发送成功: {project}#{build} -> {action}")
            return True
        else:
            logger.error(f"审批状态更新消息发送失败: {result}")
            return False
            
    except Exception as e:
        logger.error(f"发送审批状态更新消息异常: {e}")
        return False

if __name__ == '__main__':
    logger.info("启动Jenkins钉钉审批服务（支持权限控制）...")
    
    # 启动配置文件监控
    config_observer = start_config_monitor()
    
    try:
        app.run(
            host=os.getenv('HOST', '0.0.0.0'), 
            port=int(os.getenv('PORT', 8769)), 
            debug=os.getenv('DEBUG', 'False').lower() == 'true'
        )
    except KeyboardInterrupt:
        logger.info("正在停止服务...")
    finally:
        # 停止配置文件监控
        if config_observer:
            config_observer.stop()
            config_observer.join()
            logger.info("配置文件监控已停止")

