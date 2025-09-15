# -*- coding: utf-8 -*-

import time
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class ApprovalManager:
    """审批管理器 - 负责审批流程的状态管理和处理"""
    
    def __init__(self):
        # 审批状态缓存 - 避免重复审批
        self.approval_status_cache = {}
    
    def handle_approve(self, project, build, env, user, dingtalk_client):
        """处理审批同意"""
        try:
            # 生成审批唯一标识
            approval_key = f"{project}-{build}-{env}"
            
            # 检查是否已经处理过
            if approval_key in self.approval_status_cache:
                existing_status = self.approval_status_cache[approval_key]
                if existing_status['action'] != '等待审批':
                    # 已经处理过，返回状态信息
                    return {
                        'already_processed': True,
                        'status': existing_status,
                        'approval_key': approval_key
                    }
            
            logger.info(f"收到审批同意: 项目={project}, 构建={build}, 环境={env}, 用户={user}")
            
            # 记录审批状态
            self.approval_status_cache[approval_key] = {
                'action': '已同意',
                'user': user,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            
            # 发送状态更新消息到钉钉群
            dingtalk_client.send_approval_status_update(project, build, env, '已同意', user)
            
            # 这里可以调用Jenkins API继续构建
            # 或者更新构建状态
            
            return {
                'already_processed': False,
                'success': True,
                'action': '已同意',
                'project': project,
                'build': build,
                'environment': env,
                'user': user
            }
            
        except Exception as e:
            logger.error(f"处理审批同意失败: {e}")
            return {
                'already_processed': False,
                'success': False,
                'error': str(e)
            }

    def handle_reject(self, project, build, env, user, dingtalk_client):
        """处理审批拒绝"""
        try:
            # 生成审批唯一标识
            approval_key = f"{project}-{build}-{env}"
            
            # 检查是否已经处理过
            if approval_key in self.approval_status_cache:
                existing_status = self.approval_status_cache[approval_key]
                if existing_status['action'] != '等待审批':
                    # 已经处理过，返回状态信息
                    return {
                        'already_processed': True,
                        'status': existing_status,
                        'approval_key': approval_key
                    }
            
            logger.info(f"收到审批拒绝: 项目={project}, 构建={build}, 环境={env}, 用户={user}")
            
            # 记录审批状态
            self.approval_status_cache[approval_key] = {
                'action': '已拒绝',
                'user': user,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            
            # 发送状态更新消息到钉钉群
            dingtalk_client.send_approval_status_update(project, build, env, '已拒绝', user)
            
            # 这里可以调用Jenkins API停止构建
            # 或者更新构建状态
            
            return {
                'already_processed': False,
                'success': True,
                'action': '已拒绝',
                'project': project,
                'build': build,
                'environment': env,
                'user': user
            }
            
        except Exception as e:
            logger.error(f"处理审批拒绝失败: {e}")
            return {
                'already_processed': False,
                'success': False,
                'error': str(e)
            }

    def get_approval_status(self):
        """查看当前审批状态"""
        try:
            # 清理过期记录
            self.cleanup_expired_approvals()
            
            return {
                'total_approvals': len(self.approval_status_cache),
                'approvals': self.approval_status_cache,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            logger.exception("获取审批状态失败")
            raise e

    def clear_approval_status(self, approval_key):
        """清除指定的审批状态"""
        try:
            if approval_key in self.approval_status_cache:
                del self.approval_status_cache[approval_key]
                logger.info(f"已清除审批状态: {approval_key}")
                return True
            else:
                return False
        except Exception as e:
            logger.exception("清除审批状态失败")
            raise e

    def clear_all_approval_status(self):
        """清除所有审批状态"""
        try:
            count = len(self.approval_status_cache)
            self.approval_status_cache.clear()
            logger.info(f"已清除所有审批状态，共 {count} 条记录")
            return count
        except Exception as e:
            logger.exception("清除所有审批状态失败")
            raise e

    def cleanup_expired_approvals(self, max_age_hours=1):
        """清理过期的审批记录"""
        try:
            current_time = time.time()
            max_age_seconds = max_age_hours * 3600
            
            expired_keys = []
            for key, status in self.approval_status_cache.items():
                # 如果记录超过指定时间，标记为过期
                if 'created_at' in status:
                    age = current_time - status['created_at']
                    if age > max_age_seconds:
                        expired_keys.append(key)
            
            # 删除过期记录
            for key in expired_keys:
                del self.approval_status_cache[key]
                logger.info(f"清理过期审批记录: {key}")
            
            if expired_keys:
                logger.info(f"共清理 {len(expired_keys)} 条过期审批记录")
                
        except Exception as e:
            logger.error(f"清理过期审批记录失败: {e}")

    def send_approval_request(self, job_name, build_number, environment, approver_name, 
                            base_url, dingtalk_client):
        """发送审批请求"""
        try:
            # 发送钉钉审批消息
            success = dingtalk_client.send_interactive_approval(
                job_name=job_name,
                build_number=build_number,
                environment=environment,
                approver_name=approver_name,
                base_url=base_url,
                approval_status_cache=self.approval_status_cache
            )
            
            if success:
                logger.info(f"Jenkins审批请求发送成功: {job_name}#{build_number} -> {environment}")
                return {
                    'status': 'success',
                    'message': '审批请求已发送',
                    'data': {
                        'job_name': job_name,
                        'build_number': build_number,
                        'environment': environment,
                        'approver': approver_name
                    }
                }
            else:
                return {
                    'status': 'error',
                    'message': '发送审批请求失败，请检查钉钉配置'
                }
                
        except Exception as e:
            logger.exception("发送审批请求失败")
            raise e


# 创建全局审批管理器实例
approval_manager = ApprovalManager()
