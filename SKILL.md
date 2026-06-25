---
name: wechat-articles
description: >
  批量提取微信公众号文章并保存为 Markdown。
  通过微信读书 API 获取订阅公众号的文章列表，按时间/主题筛选后提取正文。
author: user
version: "2.0.0"
tags:
  - wechat
  - 公众号
  - markdown
  - 知识产权
  - 批量提取
  - 微信读书
---

# WeChat Articles Skill v2

基于微信读书的公众号文章批量提取工具，按主题分类保存为 Markdown。

## 适用场景

- 跟踪知识产权类公众号（知产库、知产力等）的最新文章
- 按主题（专利、商标、版权、商业秘密、不正当竞争）自动归类
- 批量归档公众号文章到本地 Markdown

## 首次使用（仅需一次）

```bash
wechat-articles setup
```

然后：
1. 打开浏览器访问 https://weread.qq.com 并登录
2. F12 → Console → 输入 `document.cookie` → 回车
3. 复制输出内容粘贴到命令行

Cookie 会保存到 `~/.wechat-articles/auth.json`，之后无需重复。

## 使用方式

### 交互式（推荐）

```bash
wechat-articles
```

按提示选择：公众号 → 时间范围 → 主题 → 确认提取。

### 命令行

```bash
# 从微信读书提取订阅的公众号文章
wechat-articles fetch --account 知产库 --days 30 --topic 商业秘密,专利

# 查看所有可用的公众号
wechat-articles fetch --list-accounts

# 从 URL 列表文件提取
wechat-articles fetch --urls links.txt --topic 商标

# 提取所有订阅公众号的全部文章
wechat-articles fetch --account 知产库,知产力,IPRdaily --topic all --pages 10
```

## 主题分类

内置 12 个知识产权主题（见 `topics.yaml`）：

专利 / 专利-侵权诉讼 / 专利-申请与审查 / 商标 / 商标-侵权与维权 / 版权 / 版权-新兴问题 / 商业秘密 / 不正当竞争 / 知识产权-综合 / 知识产权-海外 / 知识产权-企业实务

## 输出结构

```
output/
├── 知产库/
│   ├── 2026-06-22_中考试卷的低级错误.md
│   └── ...
└── 主题/
    ├── 商业秘密/
    │   └── 知产力_2026-06-20_商业秘密惩罚性赔偿.md
    └── ...
```

## 工作原理

```
微信读书 API (weread.qq.com/web/mp/articles)
→ 获取文章列表（originalId, 标题, 摘要, 时间）
→ originalId → mp.weixin.qq.com/s/{originalId}
→ HTTP 提取正文 → markdownify 转 Markdown
→ 主题分类 → 保存文件
```

## 添加新公众号

在 `wechat_articles/main.py` 的 `MP_ACCOUNTS` 字典中添加。bookId 格式为 `MP_WXS_xxxx`，可在微信读书书架页面查看。
