#!/usr/bin/env python3
"""
微信机器人框架
功能: 自动回复 / 群管理 / 定时任务 / AI对话
"""
import os
import json
import time
import threading
import requests
from flask import Flask, request, jsonify
from typing import Callable, Dict, Any, Optional
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# ==================== 微信API ====================
class WeChatBot:
    """微信机器人基类"""
    
    def __init__(self, wxid: str = None):
        self.wxid = wxid
        self.session = requests.Session()
        self.handlers = []
    
    def send_text(self, to_wxid: str, content: str) -> bool:
        """发送文本消息"""
        raise NotImplementedError
    
    def send_image(self, to_wxid: str, image_path: str) -> bool:
        """发送图片"""
        raise NotImplementedError
    
    def send_card(self, to_wxid: str, user_wxid: str, nickname: str) -> bool:
        """发送名片"""
        raise NotImplementedError

class WeChatAPI(WeChatBot):
    """微信网页版API (需要接入微信协议)"""
    
    def __init__(self, token: str = None):
        super().__init__()
        self.token = token
        self.api_base = "https://api.weixin.qq.com"
    
    def send_text(self, to_wxid: str, content: str) -> bool:
        """发送文本"""
        url = f"{self.api_base}/message/custom/send"
        data = {
            "touser": to_wxid,
            "msgtype": "text",
            "text": {"content": content}
        }
        
        response = requests.post(url, json=data)
        return response.status_code == 200
    
    def send_image(self, to_wxid: str, media_id: str) -> bool:
        """发送图片"""
        url = f"{self.api_base}/message/custom/send"
        data = {
            "touser": to_wxid,
            "msgtype": "image",
            "image": {"media_id": media_id}
        }
        
        response = requests.post(url, json=data)
        return response.status_code == 200

class ChatBot(WeChatBot):
    """通用聊天机器人"""
    
    def __init__(self):
        super().__init__()
        self.auto_reply = {}
        self.keywords = {}
        self.ai_handler = None
    
    def set_auto_reply(self, keyword: str, reply: str):
        """设置自动回复"""
        self.auto_reply[keyword] = reply
    
    def set_keyword_reply(self, keyword: str, reply: str):
        """设置关键词回复"""
        if keyword not in self.keywords:
            self.keywords[keyword] = []
        self.keywords[keyword].append(reply)
    
    def set_ai_handler(self, handler: Callable):
        """设置AI处理器"""
        self.ai_handler = handler
    
    def process_message(self, from_wxid: str, content: str) -> Optional[str]:
        """处理消息"""
        # 关键词匹配
        for keyword, replies in self.keywords.items():
            if keyword in content:
                return replies[0]
        
        # AI回复
        if self.ai_handler:
            return self.ai_handler(content)
        
        # 默认自动回复
        for keyword, reply in self.auto_reply.items():
            if keyword in content:
                return reply
        
        return None

# ==================== 群管理 ====================
class GroupManager:
    """群管理"""
    
    def __init__(self, bot: ChatBot):
        self.bot = bot
        self.group_rules = {}
        self.welcome_messages = {}
        self.banned_users = {}
    
    def set_welcome(self, group_wxid: str, message: str):
        """设置入群欢迎"""
        self.welcome_messages[group_wxid] = message
    
    def add_rule(self, group_wxid: str, keyword: str, action: str):
        """添加群规则"""
        if group_wxid not in self.group_rules:
            self.group_rules[group_wxid] = []
        self.group_rules[group_wxid].append({
            'keyword': keyword,
            'action': action  # 'kick' / 'warn' / 'mute'
        })
    
    def ban_user(self, group_wxid: str, user_wxid: str, duration: int = 3600):
        """踢人"""
        self.banned_users[f"{group_wxid}_{user_wxid}"] = {
            'until': time.time() + duration
        }
    
    def process_message(self, group_wxid: str, user_wxid: str, message: str) -> Optional[Dict]:
        """处理群消息"""
        # 检查是否被禁言
        key = f"{group_wxid}_{user_wxid}"
        if key in self.banned_users:
            if time.time() < self.banned_users[key]['until']:
                return {'action': 'muted'}
        
        # 检查规则
        if group_wxid in self.group_rules:
            for rule in self.group_rules[group_wxid]:
                if rule['keyword'] in message:
                    return {'action': rule['action']}
        
        return None

# ==================== 定时任务 ====================
class Scheduler:
    """定时任务"""
    
    def __init__(self):
        self.tasks = []
        self.running = False
    
    def add_task(self, interval: int, callback: Callable, *args, **kwargs):
        """添加定时任务"""
        self.tasks.append({
            'interval': interval,
            'callback': callback,
            'args': args,
            'kwargs': kwargs,
            'last_run': 0
        })
    
    def start(self):
        """启动调度器"""
        self.running = True
        thread = threading.Thread(target=self._run)
        thread.daemon = True
        thread.start()
    
    def stop(self):
        """停止调度器"""
        self.running = False
    
    def _run(self):
        while self.running:
            now = time.time()
            for task in self.tasks:
                if now - task['last_run'] >= task['interval']:
                    try:
                        task['callback'](*task['args'], **task['kwargs'])
                    except Exception as e:
                        logger.error(f"任务执行失败: {e}")
                    task['last_run'] = now
            time.sleep(1)

# ==================== Flask Webhook ====================
class WeChatWebhook:
    def __init__(self, bot: ChatBot, group_mgr: GroupManager, scheduler: Scheduler):
        self.bot = bot
        self.group_mgr = group_mgr
        self.scheduler = scheduler
    
    def handle_message(self, msg_type: str, from_wxid: str, content: str, group_wxid: str = None):
        """处理消息"""
        if group_wxid:
            # 群消息
            result = self.group_mgr.process_message(group_wxid, from_wxid, content)
            if result:
                if result['action'] == 'kick':
                    return "已将用户移出群聊"
                elif result['action'] == 'warn':
                    return "请勿发送违规内容"
            
            # 入群欢迎
            if content == '入群欢迎测试' and group_wxid in self.group_mgr.welcome_messages:
                return self.group_mgr.welcome_messages[group_wxid]
        
        # 处理消息
        reply = self.bot.process_message(from_wxid, content)
        return reply
    
    def register_routes(self, app: Flask):
        """注册路由"""
        
        @app.route('/wechat/webhook', methods=['GET'])
        def verify():
            """微信服务器验证"""
            return request.args.get('echostr', '')
        
        @app.route('/wechat/webhook', methods=['POST'])
        def webhook():
            """消息接收"""
            data = request.get_json()
            
            msg_type = data.get('msg_type')
            from_wxid = data.get('from_wxid')
            content = data.get('content', '')
            group_wxid = data.get('group_wxid')
            
            reply = self.handle_message(msg_type, from_wxid, content, group_wxid)
            
            if reply:
                return jsonify({'reply': reply})
            
            return jsonify({'success': True})
        
        @app.route('/wechat/send', methods=['POST'])
        def send_message():
            """发送消息"""
            data = request.get_json()
            to_wxid = data.get('to_wxid')
            content = data.get('content')
            
            if self.bot.send_text(to_wxid, content):
                return jsonify({'success': True})
            
            return jsonify({'error': '发送失败'}), 500

# ==================== 使用示例 ====================
def main():
    # 创建机器人
    bot = ChatBot()
    group_mgr = GroupManager(bot)
    scheduler = Scheduler()
    
    # 设置自动回复
    bot.set_keyword_reply('hello', '你好! 👋')
    bot.set_keyword_reply('help', '请访问我们的帮助中心: https://example.com')
    
    # 设置入群欢迎
    group_mgr.set_welcome('group_123', '欢迎新朋友! 🎉 请先自我介绍~')
    
    # 添加定时任务
    scheduler.add_task(3600, lambda: print("每小时任务执行"))
    scheduler.start()
    
    # 创建Webhook
    webhook = WeChatWebhook(bot, group_mgr, scheduler)
    webhook.register_routes(app)
    
    # 启动Flask
    port = int(os.environ.get('PORT', 5000))
    print(f"微信机器人启动在端口 {port}")
    app.run(host='0.0.0.0', port=port)

if __name__ == '__main__':
    main()
