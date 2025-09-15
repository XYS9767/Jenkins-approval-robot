# Jenkins钉钉Webhook审批服务

[![Python](https://img.shields.io/badge/Python-3.7+-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-2.3+-green.svg)](https://flask.palletsprojects.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

一个集成Jenkins和钉钉的Webhook服务，支持自动化部署审批流程、权限控制和状态通知。

## ✨ 功能特性

- 🔐 **权限控制**: 基于用户和项目的精细化权限管理
- 📱 **钉钉集成**: 交互式审批消息、状态通知
- 🔄 **实时监控**: 配置文件热重载、审批状态追踪
- 🚀 **易于部署**: 模块化设计、Docker支持
- 📊 **审计日志**: 完整的操作记录和审批历史
- 🛡️ **安全防护**: 请求签名验证、防重放攻击

## 🏗️ 系统架构

```
jenkins-dingtalk-webhook/
├── main.py                 # 应用主入口
├── config_manager.py       # 配置文件管理
├── permission_service.py   # 权限验证服务
├── webhook_handler.py      # Webhook请求处理
├── dingtalk_client.py      # 钉钉API集成
├── approval_manager.py     # 审批流程管理
├── api_routes.py           # API路由定义
├── utils.py                # 工具函数
├── requirements.txt        # Python依赖
├── config/
│   └── approvers.json      # 审批人配置
├── docs/
│   └── README_modules.md   # 模块化说明
└── examples/
    ├── pipeline.txt        # Jenkins Pipeline示例
    └── webhook_server_original.py # 原始代码备份
```

## 🚀 快速开始

### 1. 环境准备

```bash
# 克隆项目
git clone <repository-url>
cd jenkins-dingtalk-webhook

# 安装依赖
pip install -r requirements.txt
```

### 2. 环境变量配置

创建 `.env` 文件：

```bash
# Jenkins配置
JENKINS_URL=http://your-jenkins-server:8080
JENKINS_USERNAME=admin
JENKINS_PASSWORD=your-password

# 钉钉配置
DINGTALK_APP_KEY=your-app-key
DINGTALK_APP_SECRET=your-app-secret
DINGTALK_CORP_ID=your-corp-id
DINGTALK_ROBOT_TOKEN=your-robot-token

# 服务配置
HOST=0.0.0.0
PORT=8769
DEBUG=false

# 安全配置
WEBHOOK_AUTH_TOKEN=your-auth-token
SIGNATURE_SECRET_KEY=your-secret-key
```

### 3. 配置审批人

编辑 `config/approvers.json`:

```json
{
  "approvers": [
    {
      "id": "approver1",
      "name": "张三",
      "dingtalk_id": "user123",
      "active": true,
      "permissions": {
        "environments": ["test", "production"],
        "projects": ["*"],
        "actions": ["confirm", "cancel"]
      }
    }
  ],
  "environments": {
    "test": {"require_approval": false},
    "production": {"require_approval": true}
  },
  "project_rules": {
    "web-frontend": {
      "production": ["approver1"]
    }
  }
}
```

### 4. 启动服务

```bash
# 直接运行
python main.py

# 或使用Docker
docker build -t jenkins-dingtalk-webhook .
docker run -p 8769:8769 --env-file .env jenkins-dingtalk-webhook
```

## 📚 API文档

### 核心接口

- `GET /health` - 健康检查
- `GET /jenkins/webhook` - Jenkins回调接口
- `POST /api/send-approval` - 发送审批请求
- `POST /api/notify` - 发送通知消息
- `GET /api/approvers` - 获取审批人列表
- `GET /api/approval-status` - 查看审批状态

### Jenkins Pipeline集成

```groovy
stage('钉钉审批') {
    steps {
        script {
            def approvalData = [
                job_name: env.JOB_NAME,
                build_number: env.BUILD_NUMBER,
                environment: "production",
                approver_name: "管理员",
                base_url: "http://your-webhook-server:8769"
            ]
            
            httpRequest(
                httpMode: 'POST',
                url: 'http://your-webhook-server:8769/api/send-approval',
                contentType: 'APPLICATION_JSON',
                requestBody: groovy.json.JsonOutput.toJson(approvalData)
            )
        }
    }
}
```

## 🔧 配置说明

### 权限系统

- **用户权限**: 基于钉钉用户ID的权限控制
- **项目权限**: 支持通配符`*`或具体项目名
- **环境权限**: 测试/生产环境分离
- **操作权限**: 审批同意/拒绝权限控制

### 审批流程

1. Jenkins Pipeline触发审批请求
2. 系统验证用户权限
3. 发送钉钉交互式消息
4. 用户点击审批按钮
5. 系统处理审批结果
6. 发送状态更新通知

## 🐛 故障排除

### 常见问题

1. **模块导入错误**
   ```bash
   # 检查Python路径
   python -c "import sys; print(sys.path)"
   ```

2. **配置文件加载失败**
   ```bash
   # 检查配置文件格式
   python -m json.tool config/approvers.json
   ```

3. **钉钉消息发送失败**
   - 检查机器人Token是否正确
   - 验证网络连接
   - 确认IP白名单设置

### 日志查看

```bash
# 查看服务日志
tail -f webhook_server.log

# 调试模式运行
DEBUG=true python main.py
```

## 🤝 贡献指南

1. Fork 项目
2. 创建功能分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建 Pull Request

## 📄 许可证

本项目采用 MIT 许可证 - 查看 [LICENSE](LICENSE) 文件了解详情。

## 🙏 致谢

- [Flask](https://flask.palletsprojects.com/) - Web框架
- [Jenkins API](https://python-jenkins.readthedocs.io/) - Jenkins集成
- [钉钉开放平台](https://developers.dingtalk.com/) - 钉钉API

## 📞 支持

- 📧 Email: your-email@example.com
- 💬 钉钉群: 123456789
- 🐛 Issues: [GitHub Issues](https://github.com/your-repo/issues)

---

⭐ 如果这个项目对你有帮助，请给个Star支持一下！
