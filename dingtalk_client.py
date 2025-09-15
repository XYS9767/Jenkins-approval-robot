# -*- coding: utf-8 -*-

import os
import time
import requests
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class DingTalkClient:
    """钉钉客户端 - 负责钉钉消息发送和交互"""
    
    def __init__(self, robot_token=None):
        self.robot_token = robot_token or os.getenv('DINGTALK_ROBOT_TOKEN')
        self.base_url = "https://oapi.dingtalk.com/robot/send"
        
    def send_interactive_approval(self, job_name, build_number, environment, approver_name, 
                                base_url, approval_status_cache):
        """发送钉钉交互式审批消息"""
        if not self.robot_token:
            logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过钉钉消息发送")
            return False
        
        # 生成审批唯一标识
        approval_key = f"{job_name}-{build_number}-{environment}"
        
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
        
        url = f"{self.base_url}?access_token={self.robot_token}"
        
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

    def send_notification(self, notification_type, project, build, environment, message):
        """发送钉钉通知消息"""
        if not self.robot_token:
            logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过钉钉通知发送")
            return False

        url = f"{self.base_url}?access_token={self.robot_token}"
        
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

    def send_approval_status_update(self, project, build, environment, action, user):
        """发送审批状态更新消息到钉钉群"""
        if not self.robot_token:
            logger.warning("未配置DINGTALK_ROBOT_TOKEN，跳过状态更新消息发送")
            return False
        
        url = f"{self.base_url}?access_token={self.robot_token}"
        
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


# 创建全局钉钉客户端实例
dingtalk_client = DingTalkClient()
