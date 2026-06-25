"""搜狗微信搜索：通过公众号名称发现文章列表"""

import html
import re
import time
import urllib.parse
from dataclasses import dataclass
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from wechat_articles.filter import ArticleInfo, parse_wechat_time


SOGOU_SEARCH_URL = "https://weixin.sogou.com/weixin"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}


@dataclass
class SogouArticle:
    """搜狗搜索结果中的文章"""
    title: str
    url: str
    summary: str
    publish_time: datetime | None
    account: str


class SogouSearcher:
    """搜狗微信搜索器"""

    def __init__(self, delay: float = 2.0) -> None:
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.delay = delay

    def _resolve_url(self, sogou_url: str) -> str:
        """解析搜狗跳转链接，获取真实微信文章 URL"""
        # 搜狗链接通常是 /link?url=... 格式
        if not sogou_url.startswith("http"):
            sogou_url = "https://weixin.sogou.com" + sogou_url

        try:
            resp = self.session.get(sogou_url, allow_redirects=False, timeout=10)
            if resp.status_code in (301, 302) and "Location" in resp.headers:
                return resp.headers["Location"]
            # 有些链接在页面 JS 中
            if resp.status_code == 200:
                match = re.search(r'url\s*[=:]\s*["\']([^"\']+mp\.weixin\.qq\.com[^"\']+)', resp.text)
                if match:
                    return html.unescape(match.group(1))
        except Exception:
            pass
        return sogou_url

    def _parse_list_page(self, html_text: str) -> list[SogouArticle]:
        """解析搜狗搜索结果列表页"""
        soup = BeautifulSoup(html_text, "html.parser")
        articles = []

        # 搜狗搜索结果项的 CSS 选择器
        items = soup.select("ul.news-list li")

        for item in items:
            try:
                # 标题和链接
                title_tag = item.select_one("h3 a")
                if not title_tag:
                    continue
                title = title_tag.get_text(strip=True)
                sogou_link = title_tag.get("href", "")
                real_url = self._resolve_url(sogou_link) if sogou_link else ""

                # 摘要
                summary_tag = item.select_one("p")
                summary = summary_tag.get_text(strip=True) if summary_tag else ""

                # 公众号和时间
                account_tag = item.select_one("a.account")
                account = account_tag.get_text(strip=True) if account_tag else ""

                time_tag = item.select_one("span.s2")
                time_str = time_tag.get_text(strip=True) if time_tag else ""
                publish_time = parse_wechat_time(time_str)

                articles.append(SogouArticle(
                    title=title,
                    url=real_url,
                    summary=summary,
                    publish_time=publish_time,
                    account=account,
                ))
            except Exception:
                continue

        return articles

    def search_by_account(self, account_name: str, pages: int = 3) -> list[ArticleInfo]:
        """按公众号名称搜索文章"""
        all_results = []
        query = f"{account_name}"

        for page in range(1, pages + 1):
            params = {
                "type": 2,  # 搜索文章
                "query": query,
                "page": page,
            }

            try:
                resp = self.session.get(
                    SOGOU_SEARCH_URL,
                    params=params,
                    timeout=15,
                )
                resp.raise_for_status()

                # 检查是否被反爬
                if "请输入验证码" in resp.text or "verify" in resp.text.lower():
                    print(f"[!] 搜狗搜索触发验证码，第 {page} 页及之后结果可能不完整")
                    break

                sogou_articles = self._parse_list_page(resp.text)

                # 筛选属于目标公众号的文章
                for sa in sogou_articles:
                    # 如果 account 字段匹配，或者标题/摘要中包含公众号名
                    if (account_name in sa.account or
                        account_name in sa.title or
                        account_name in sa.summary or
                        not sa.account):  # 未识别出公众号时也保留
                        all_results.append(ArticleInfo(
                            title=sa.title,
                            url=sa.url,
                            publish_time=sa.publish_time,
                            summary=sa.summary,
                            account=sa.account or account_name,
                        ))

                if not sogou_articles:
                    break

                if page < pages:
                    time.sleep(self.delay)

            except requests.RequestException as e:
                print(f"[!] 搜索第 {page} 页失败: {e}")
                break

        return all_results

    def search_by_keyword(self, keyword: str, pages: int = 2) -> list[ArticleInfo]:
        """按关键词搜索文章（跨公众号）"""
        all_results = []

        for page in range(1, pages + 1):
            params = {
                "type": 2,
                "query": keyword,
                "page": page,
            }

            try:
                resp = self.session.get(SOGOU_SEARCH_URL, params=params, timeout=15)
                resp.raise_for_status()

                if "请输入验证码" in resp.text:
                    print(f"[!] 搜狗搜索触发验证码")
                    break

                sogou_articles = self._parse_list_page(resp.text)
                for sa in sogou_articles:
                    all_results.append(ArticleInfo(
                        title=sa.title,
                        url=sa.url,
                        publish_time=sa.publish_time,
                        summary=sa.summary,
                        account=sa.account,
                    ))

                if not sogou_articles:
                    break
                if page < pages:
                    time.sleep(self.delay)

            except requests.RequestException as e:
                print(f"[!] 搜索失败: {e}")
                break

        return all_results
