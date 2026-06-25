"""微信读书公众号文章 API"""

import json
import subprocess as subprocess_module
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from wechat_articles.auth import get_cookie_header
from wechat_articles.filter import ArticleInfo


WEIXIN_ARTICLE_URL = "https://mp.weixin.qq.com/s/{}"
WEREAD_MP_ARTICLES_URL = "https://weread.qq.com/web/mp/articles"


@dataclass
class MPArticle:
    """微信读书返回的公众号文章数据"""
    original_id: str
    title: str
    content: str  # 摘要
    mp_name: str
    publish_time: int  # unix timestamp
    read_num: int
    like_num: int

    def to_article_info(self) -> ArticleInfo:
        return ArticleInfo(
            title=self.title,
            url=WEIXIN_ARTICLE_URL.format(self.original_id),
            publish_time=datetime.fromtimestamp(self.publish_time),
            summary=self.content,
            account=self.mp_name,
        )

    def to_url(self) -> str:
        """生成 mp.weixin.qq.com 文章链接"""
        return WEIXIN_ARTICLE_URL.format(self.original_id)


class WeReadAPI:
    """通过微信读书内部 API 获取公众号文章列表"""

    def __init__(self, cookies: Optional[str] = None, delay: float = 1.0) -> None:
        self.cookies = cookies or get_cookie_header()
        self.delay = delay
        if not self.cookies:
            raise ValueError(
                "未配置微信读书 Cookie。请运行: wechat-articles setup"
            )

    def get_articles(
        self, book_id: str, offset: int = 0, count: int = 20
    ) -> list[MPArticle]:
        """获取指定公众号的文章列表

        Args:
            book_id: 公众号的 bookId（格式: MP_WXS_xxxx）
            offset: 分页偏移
            count: 每次获取数量，最大 20
        """
        url = f"{WEREAD_MP_ARTICLES_URL}?bookId={book_id}&offset={offset}&count={min(count, 20)}"

        try:
            cmd = [
                "curl", "-4", "-s", "--max-time", "60", "-L",
                "--connect-timeout", "30",
                "-H", f"Cookie: {self.cookies}",
                "-H", "Referer: https://weread.qq.com/",
                "-H", "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                url,
            ]
            result = subprocess_module.run(cmd, capture_output=True, text=True, timeout=70)
            if result.returncode != 0 or not result.stdout.strip():
                print(f"  [!] 获取文章列表失败: curl rc={result.returncode}")
                return []
            data = json.loads(result.stdout)
            return self._parse_articles(data)
        except subprocess_module.TimeoutExpired:
            print(f"  [!] 获取文章列表超时")
            return []
        except json.JSONDecodeError as e:
            print(f"  [!] API 返回非 JSON: {e}")
            return []
        except FileNotFoundError:
            print(f"  [!] 系统未安装 curl")
            return []
        except Exception as e:
            print(f"  [!] 获取文章列表失败: {e}")
            return []

    def get_all_articles(
        self,
        book_id: str,
        max_pages: int = 10,
        count_per_page: int = 20,
    ) -> list[MPArticle]:
        """获取全部文章列表（自动翻页）

        Args:
            book_id: 公众号 bookId
            max_pages: 最大翻页数（防止无限拉取）
            count_per_page: 每页数量
        """
        all_articles = []
        for page in range(max_pages):
            offset = page * count_per_page
            articles = self.get_articles(book_id, offset=offset, count=count_per_page)
            if not articles:
                break
            all_articles.extend(articles)
            if page < max_pages - 1:
                time.sleep(self.delay)
        return all_articles

    @staticmethod
    def _parse_articles(data: dict) -> list[MPArticle]:
        """解析文章列表 JSON"""
        articles = []
        for review in data.get("reviews", []):
            for sub in review.get("subReviews", []):
                mp_info = (
                    sub.get("review", {})
                    .get("mpInfo", {})
                )
                if not mp_info:
                    continue

                try:
                    articles.append(MPArticle(
                        original_id=mp_info["originalId"],
                        title=mp_info["title"],
                        content=mp_info.get("content", ""),
                        mp_name=mp_info["mp_name"],
                        publish_time=mp_info["time"],
                        read_num=mp_info.get("readNum", 0),
                        like_num=mp_info.get("likeNum", 0),
                    ))
                except KeyError:
                    continue
        return articles
