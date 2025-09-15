# -*- coding: utf-8 -*-

import os
import logging
from flask import Flask
from dotenv import load_dotenv

# 导入所有模块
from config_manager import config_manager
from dingtalk_client import dingtalk_client
from approval_manager import approval_manager
from permission_service import permission_manager, dingtalk_auth
from webhook_handler import WebhookHandler
from api_routes import create_api_blueprint

# 加载环境变量
load_dotenv()

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def create_app():
    """创建Flask应用"""
    app = Flask(__name__)
    
    # Jenkins配置
    jenkins_config = {
        'url': os.getenv('JENKINS_URL', 'http://localhost:8080'),
        'username': os.getenv('JENKINS_USERNAME', 'admin'),
        'password': os.getenv('JENKINS_PASSWORD', '123456')
    }
    
    # Webhook认证Token
    webhook_auth_token = os.getenv('WEBHOOK_AUTH_TOKEN', '123456')
    
    # 创建Webhook处理器
    webhook_handler = WebhookHandler(
        jenkins_config=jenkins_config,
        webhook_auth_token=webhook_auth_token,
        permission_manager=permission_manager,
        dingtalk_auth=dingtalk_auth
    )
    
    # 创建API蓝图并注册
    api_bp = create_api_blueprint(
        config_manager=config_manager,
        approval_manager=approval_manager,
        dingtalk_client=dingtalk_client,
        webhook_handler=webhook_handler,
        permission_manager=permission_manager
    )
    
    app.register_blueprint(api_bp)
    
    return app

def start_services():
    """启动服务和监控"""
    logger.info("启动Jenkins钉钉审批服务（支持权限控制）...")
    
    # 启动配置文件监控
    config_observer = config_manager.start_config_monitor()
    
    return config_observer

def main():
    """主函数"""
    try:
        # 创建应用
        app = create_app()
        
        # 启动服务
        config_observer = start_services()
        
        # 运行应用
        app.run(
            host=os.getenv('HOST', '0.0.0.0'), 
            port=int(os.getenv('PORT', 8769)), 
            debug=os.getenv('DEBUG', 'False').lower() == 'true'
        )
        
    except KeyboardInterrupt:
        logger.info("正在停止服务...")
    finally:
        # 停止配置文件监控
        if 'config_observer' in locals() and config_observer:
            config_manager.stop_config_monitor()

if __name__ == '__main__':
    main()
