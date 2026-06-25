# WeChat Articles — 微信公众号文章批量提取工具

从微信读书内部 API 获取订阅公众号的文章列表，下载完整正文（含图片），按知识产权主题自动分类，输出为本地 Markdown 文件。

## 原理

```
微信读书书架 API (weread.qq.com)         微信公众号页面 (mp.weixin.qq.com)
        │                                        │
  Cookie 鉴权                                 反爬对抗
  wr_vid + wr_skey                        curl + IPv4 + Header 顺序
        │                                        │
  ┌─────▼──────┐                          ┌──────▼──────┐
  │ 文章列表    │   originalId ──────────→ │ 正文 HTML   │
  │ 标题/摘要   │                          │ 图片下载    │
  │ 发布时间    │                          │ Markdown 化 │
  └────────────┘                          └──────┬──────┘
                                                  │
                                          ┌───────▼───────┐
                                          │ .md + images/ │
                                          └───────────────┘
```

**为什么不用爬虫？** 微信读书 App 内置公众号阅读功能，`weread.qq.com/web/mp/articles` 是一个内部 JSON API，用浏览器 Cookie 即可调用，返回结构化的文章元数据。正文从 `mp.weixin.qq.com` 用 curl 下载（绕过 Python HTTP 库的 TLS 指纹检测）。

## 安装

```bash
git clone https://github.com/yourname/wechat-articles.git
cd wechat-articles
pip install -e .
```

## 配置

### 1. 获取 Cookie

1. 打开浏览器，访问 https://weread.qq.com ，微信扫码登录
2. 按 F12 → Console，输入 `document.cookie`，回车
3. 复制输出的内容（格式如 `wr_vid=xxx; wr_skey=yyy; ...`）

### 2. 保存 Cookie

```bash
wechat-articles setup
# 或者直接保存到文件:
mkdir -p ~/.wechat-articles
echo '{"wr_vid":"你的VID","wr_skey":"你的SKEY"}' > ~/.wechat-articles/auth.json
```

Cookie 保存在 `~/.wechat-articles/auth.json`，`wr_skey` 约 2 小时过期，需定期刷新。

## 使用

### 命令行

```bash
# 提取知产库最近 30 天的商标文章
wechat-articles fetch -a 知产库 -d 30 -t 商标

# 提取多个公众号，所有主题
wechat-articles fetch -a 知产库,知产力 -t all -p 5

# 列出所有预置公众号
wechat-articles fetch -l
```

### 交互式

```bash
wechat-articles
```

按提示选择公众号、时间范围、主题即可。

### 自定义主题

编辑 `topics.yaml`：

```yaml
topics:
  商标:
    keywords:
      - 商标
      - 商标侵权
      - 驰名商标
    accounts:
      - 知产力
      - 知产库
```

### 自定义公众号

编辑 `wechat_articles/main.py` 中的 `MP_ACCOUNTS` 字典，添加你的公众号名称和 bookId：

```python
MP_ACCOUNTS = {
    "你的公众号名称": "MP_WXS_xxxxxxxx",
}
```

bookId 可从微信读书书架 URL 中获取，或从 `wechat-articles fetch -l` 查看已配置列表。

## 输出结构

```
output/
├── 知产库/                              ← 按公众号
│   ├── 2026-06-18_“华为”是中国的.md
│   ├── “华为”是中国的_images/            ← 每篇文章的图片
│   │   ├── img_001.png
│   │   └── img_002.jpg
│   └── ...
│
└── 主题/                                ← 按主题交叉索引
    ├── 商标/知产库/...
    ├── 商业秘密/知产力/...
    ├── 专利/...
    └── ...
```

每篇 Markdown 含完整 frontmatter：

```yaml
---
title: "荣耀商标案改判3000万｜二审判决书"
author: "知产库"
account: "知产库"
date: "2026-05-25 18:30:00"
source: "https://mp.weixin.qq.com/s/..."
tags: ["商标"]
---
```

## 预置主题

| 主题 | 典型场景 |
|------|----------|
| 专利 | 专利申请、侵权诉讼、无效宣告 |
| 商标 | 商标注册、驰名商标、商标侵权 |
| 版权 | 著作权、软件著作权、AIGC 版权 |
| 商业秘密 | 技术秘密、保密协议、竞业限制 |
| 不正当竞争 | 虚假宣传、商业诋毁、数据抓取 |
| 知识产权-综合 | 知识产权战略、知识产权法院 |
| 知识产权-海外 | 337 调查、跨境侵权、PCT |
| 知识产权-企业实务 | 知识产权管理、FTO、知识产权质押 |

## 反爬对抗

| 检测点 | 对抗方式 |
|--------|----------|
| TLS 指纹 | curl subprocess（系统原生 TLS） |
| IPv6 路由 | `curl -4` 强制 IPv4 |
| Header 顺序 | Referer 在 User-Agent 前面 |
| 间歇超时 | 120s 超时 + 3 次重试 |
| 图片防盗链 | Referer 头 + curl 下载 |

## License

MIT
