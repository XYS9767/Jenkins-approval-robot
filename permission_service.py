# -*- coding: utf-8 -*-

import os
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class PermissionManager:
    """权限管理器 - 负责用户权限验证和管理"""
    
    def __init__(self, permissions_file=None):
        self.permissions_file = permissions_file or os.getenv('PERMISSIONS_FILE', 'permissions.json')
        self.permissions_cache = {}
        self.load_permissions()
    
    def load_permissions(self):
        """加载权限配置"""
        try:
            if os.path.exists(self.permissions_file):
                with open(self.permissions_file, 'r', encoding='utf-8') as f:
                    self.permissions_cache = json.load(f)
                logger.info("权限配置文件已加载")
            else:
                logger.warning(f"权限配置文件不存在: {self.permissions_file}")
                self.permissions_cache = {}
        except Exception as e:
            logger.error(f"加载权限配置文件失败: {e}")
            self.permissions_cache = {}
    
    def check_permission(self, user_id, project, environment, action):
        """检查用户权限"""
        try:
            user_permissions = self.permissions_cache.get(user_id, {})
            
            # 检查是否有管理员权限
            if user_permissions.get('is_admin', False):
                logger.info(f"用户 {user_id} 拥有管理员权限")
                return True
            
            # 检查项目权限
            allowed_projects = user_permissions.get('projects', [])
            if '*' not in allowed_projects and project not in allowed_projects:
                logger.warning(f"用户 {user_id} 没有项目 {project} 的权限")
                return False
            
            # 检查环境权限
            allowed_environments = user_permissions.get('environments', [])
            if environment not in allowed_environments:
                logger.warning(f"用户 {user_id} 没有环境 {environment} 的权限")
                return False
            
            # 检查操作权限
            allowed_actions = user_permissions.get('actions', ['confirm', 'cancel'])
            if action not in allowed_actions:
                logger.warning(f"用户 {user_id} 没有操作 {action} 的权限")
                return False
            
            logger.info(f"用户 {user_id} 权限验证通过: {project}/{environment}/{action}")
            return True
            
        except Exception as e:
            logger.error(f"权限检查失败: {e}")
            return False
    
    def get_user_permissions(self, user_id):
        """获取用户权限信息"""
        return self.permissions_cache.get(user_id, {})
    
    def save_approval_log(self, log_entry):
        """保存审批日志"""
        try:
            # 这里可以实现保存到数据库或文件的逻辑
            # 目前只是记录到日志
            logger.info(f"审批日志保存: {json.dumps(log_entry, ensure_ascii=False)}")
        except Exception as e:
            logger.error(f"保存审批日志失败: {e}")


class DingTalkAuth:
    """钉钉认证服务 - 负责钉钉用户认证和信息获取"""
    
    def __init__(self, app_key=None, app_secret=None, corp_id=None):
        self.app_key = app_key or os.getenv('DINGTALK_APP_KEY')
        self.app_secret = app_secret or os.getenv('DINGTALK_APP_SECRET')
        self.corp_id = corp_id or os.getenv('DINGTALK_CORP_ID')
        self.access_token = None
        self.token_expire_time = 0
    
    def get_access_token(self):
        """获取钉钉访问令牌"""
        import time
        import requests
        
        try:
            # 检查token是否过期
            if self.access_token and time.time() < self.token_expire_time:
                return self.access_token
            
            if not self.app_key or not self.app_secret:
                logger.warning("钉钉App配置不完整，无法获取访问令牌")
                return None
            
            url = "https://oapi.dingtalk.com/gettoken"
            params = {
                'appkey': self.app_key,
                'appsecret': self.app_secret
            }
            
            response = requests.get(url, params=params, timeout=10)
            result = response.json()
            
            if result.get('errcode') == 0:
                self.access_token = result.get('access_token')
                # 提前5分钟过期
                self.token_expire_time = time.time() + result.get('expires_in', 7200) - 300
                logger.info("钉钉访问令牌获取成功")
                return self.access_token
            else:
                logger.error(f"获取钉钉访问令牌失败: {result}")
                return None
                
        except Exception as e:
            logger.error(f"获取钉钉访问令牌异常: {e}")
            return None
    
    def get_user_info(self, user_id):
        """获取钉钉用户信息"""
        import requests
        
        try:
            access_token = self.get_access_token()
            if not access_token:
                logger.warning("无法获取访问令牌，跳过用户信息获取")
                # 返回一个基本的用户信息，保证服务可用
                return {
                    'userid': user_id,
                    'name': f'用户_{user_id}',
                    'mobile': '',
                    'email': ''
                }
            
            url = f"https://oapi.dingtalk.com/topapi/v2/user/get"
            params = {
                'access_token': access_token
            }
            data = {
                'userid': user_id
            }
            
            response = requests.post(url, params=params, json=data, timeout=10)
            result = response.json()
            
            if result.get('errcode') == 0:
                user_info = result.get('result', {})
                logger.info(f"获取用户信息成功: {user_id}")
                return user_info
            else:
                logger.error(f"获取用户信息失败: {result}")
                # 返回一个基本的用户信息，保证服务可用
                return {
                    'userid': user_id,
                    'name': f'用户_{user_id}',
                    'mobile': '',
                    'email': ''
                }
                
        except Exception as e:
            logger.error(f"获取用户信息异常: {e}")
            # 返回一个基本的用户信息，保证服务可用
            return {
                'userid': user_id,
                'name': f'用户_{user_id}',
                'mobile': '',
                'email': ''
            }


# 创建全局服务实例
permission_manager = PermissionManager()
dingtalk_auth = DingTalkAuth()
