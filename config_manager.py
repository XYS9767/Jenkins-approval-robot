# -*- coding: utf-8 -*-

import os
import json
import time
import threading
import logging
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

logger = logging.getLogger(__name__)

class ConfigManager:
    """配置管理器 - 负责配置文件的加载、缓存和监控"""
    
    def __init__(self, config_dir=None):
        self.config_dir = config_dir or os.path.join(os.path.dirname(__file__), 'config')
        self.approvers_config_file = os.path.join(self.config_dir, 'approvers.json')
        
        # 配置缓存和锁
        self.config_cache = {
            'config': {},
            'last_modified': {}
        }
        self.config_lock = threading.RLock()
        self.observer = None
    
    def load_config_files(self):
        """加载配置文件"""
        with self.config_lock:
            try:
                # 加载合并后的配置文件
                if os.path.exists(self.approvers_config_file):
                    with open(self.approvers_config_file, 'r', encoding='utf-8') as f:
                        self.config_cache['config'] = json.load(f)
                        self.config_cache['last_modified']['config'] = os.path.getmtime(self.approvers_config_file)
                        logger.info("配置文件已加载")
                else:
                    logger.warning(f"配置文件不存在: {self.approvers_config_file}")
                        
            except Exception as e:
                logger.error(f"加载配置文件失败: {e}")

    def get_approvers(self):
        """获取审批人列表"""
        with self.config_lock:
            config = self.config_cache.get('config', {})
            return config.get('approvers', [])

    def get_active_approvers(self):
        """获取激活状态的审批人"""
        return [approver for approver in self.get_approvers() if approver.get('active', True)]

    def get_approver_by_id(self, approver_id):
        """根据ID获取审批人信息"""
        for approver in self.get_approvers():
            if approver.get('id') == approver_id:
                return approver
        return None

    def get_approver_by_dingtalk_id(self, dingtalk_id):
        """根据钉钉ID获取审批人信息"""
        for approver in self.get_approvers():
            if approver.get('dingtalk_id') == dingtalk_id:
                return approver
        return None

    def get_project_preferred_approvers(self, project_name, environment):
        """获取项目环境的首选审批人"""
        with self.config_lock:
            config = self.config_cache.get('config', {})
            project_rules = config.get('project_rules', {})
            if project_name in project_rules:
                return project_rules[project_name].get(environment, [])
            return []

    def get_environment_config(self, env_name):
        """获取环境配置"""
        with self.config_lock:
            config = self.config_cache.get('config', {})
            return config.get('environments', {}).get(env_name)

    def get_suitable_approvers(self, project_name, environment):
        """根据项目和环境获取合适的审批人"""
        suitable_approvers = []
        
        # 获取项目的首选审批人
        preferred_approvers = self.get_project_preferred_approvers(project_name, environment)
        
        for approver in self.get_active_approvers():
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

    def get_config(self):
        """获取完整配置"""
        with self.config_lock:
            return self.config_cache.get('config', {}).copy()

    def get_config_status(self):
        """获取配置状态信息"""
        with self.config_lock:
            config = self.config_cache.get('config', {})
            approvers_count = len(config.get('approvers', []))
            active_approvers_count = len(self.get_active_approvers())
            environments_count = len(config.get('environments', {}))
            project_rules_count = len(config.get('project_rules', {}))
            
            return {
                'path': self.approvers_config_file,
                'exists': os.path.exists(self.approvers_config_file),
                'last_modified': self.config_cache.get('last_modified', {}).get('config'),
                'total_approvers': approvers_count,
                'active_approvers': active_approvers_count,
                'environments': environments_count,
                'project_rules': project_rules_count
            }

    def start_config_monitor(self):
        """启动配置文件监控"""
        if not os.path.exists(self.config_dir):
            os.makedirs(self.config_dir)
            logger.info(f"创建配置目录: {self.config_dir}")
        
        # 初始加载配置
        self.load_config_files()
        
        # 启动文件监控
        event_handler = ConfigFileHandler(self)
        self.observer = Observer()
        self.observer.schedule(event_handler, self.config_dir, recursive=False)
        self.observer.start()
        logger.info("配置文件监控已启动")
        
        return self.observer

    def stop_config_monitor(self):
        """停止配置文件监控"""
        if self.observer:
            self.observer.stop()
            self.observer.join()
            logger.info("配置文件监控已停止")


class ConfigFileHandler(FileSystemEventHandler):
    """监控配置文件变化并自动重新加载"""
    
    def __init__(self, config_manager):
        self.config_manager = config_manager
    
    def on_modified(self, event):
        if event.is_directory:
            return
            
        file_path = event.src_path
        if file_path.endswith('.json') and 'approvers.json' in file_path:
            logger.info(f"检测到配置文件变化: {file_path}")
            time.sleep(0.5)  # 等待文件写入完成
            self.config_manager.load_config_files()


# 创建全局配置管理器实例
config_manager = ConfigManager()
