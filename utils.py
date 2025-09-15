# -*- coding: utf-8 -*-

import os
import time
import hashlib
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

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

def verify_request_signature(user_id, timestamp, signature, webhook_auth_token):
    """验证请求签名"""
    secret_key = os.getenv('SIGNATURE_SECRET_KEY', webhook_auth_token)
    expected_signature = generate_secure_token(user_id, timestamp, secret_key)
    return signature == expected_signature

def generate_secure_token(user_id, timestamp, secret_key):
    """生成安全令牌"""
    data = f"{user_id}:{timestamp}:{secret_key}"
    return hashlib.sha256(data.encode()).hexdigest()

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

def log_approval_action(user_id, action, job_name, build_number, result, ip_address, 
                       user_agent=None, reason=None, permission_manager=None):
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
        "user_agent": user_agent or 'Unknown'
    }
    
    logger.info(f"Approval action: {log_entry}")
    
    # 可以扩展为写入数据库
    if permission_manager:
        try:
            permission_manager.save_approval_log(log_entry)
        except Exception as e:
            logger.error(f"保存审批日志失败: {e}")
