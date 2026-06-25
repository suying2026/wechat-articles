"""微信读书 Cookie 管理：一键复制 + 本地持久化"""

import json
import re
from pathlib import Path
from typing import Dict, Optional


AUTH_FILE = Path.home() / ".wechat-articles" / "auth.json"


def save_cookies(cookie_text: str) -> Dict[str, str]:
    """保存 Cookie 文本到本地文件

    Args:
        cookie_text: 从浏览器复制的一整段 Cookie 字符串
                     格式如: "wr_vid=123; wr_name=alice; ..."
    """
    cookies = _parse_cookie_string(cookie_text)
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(AUTH_FILE, "w", encoding="utf-8") as f:
        json.dump(cookies, f, indent=2, ensure_ascii=False)

    return cookies


def load_cookies() -> Optional[Dict[str, str]]:
    """加载已保存的 Cookie"""
    if not AUTH_FILE.exists():
        return None
    with open(AUTH_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def get_cookie_header() -> Optional[str]:
    """获取 Cookie HTTP Header 值"""
    cookies = load_cookies()
    if not cookies:
        return None
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


def _parse_cookie_string(text: str) -> Dict[str, str]:
    """解析 Cookie 字符串为字典"""
    cookies = {}
    # 支持两种格式:
    # 1. "wr_vid=123; wr_name=alice"
    # 2. "wr_vid=123\nwr_name=alice"
    pairs = re.split(r"[;\n]+", text)
    for pair in pairs:
        pair = pair.strip()
        if "=" in pair:
            key, _, value = pair.partition("=")
            cookies[key.strip()] = value.strip()
    return cookies


def is_authenticated() -> bool:
    """检查是否已认证"""
    cookies = load_cookies()
    if not cookies:
        return False
    return "wr_vid" in cookies


def setup_instructions() -> str:
    """返回设置说明"""
    return """
╔══════════════════════════════════════════════════════╗
║         微信读书 Cookie 设置（仅需一次）               ║
╠══════════════════════════════════════════════════════╣
║                                                      ║
║  1. 打开浏览器，访问 https://weread.qq.com            ║
║     如未登录，请微信扫码登录                           ║
║                                                      ║
║  2. 按 F12 打开开发者工具                              ║
║                                                      ║
║  3. 切换到 Console（控制台）标签页                     ║
║                                                      ║
║  4. 输入以下命令并回车：                                ║
║     document.cookie                                   ║
║                                                      ║
║  5. 复制输出的内容并粘贴到下面                          ║
║     (格式如: wr_vid=123456; wr_name=xxx; ...)         ║
║                                                      ║
╚══════════════════════════════════════════════════════╝
"""
