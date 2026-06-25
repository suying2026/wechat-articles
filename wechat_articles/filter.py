"""筛选逻辑：时间范围 + 主题匹配"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass
class ArticleInfo:
    """文章信息"""
    title: str
    url: str
    publish_time: datetime | None = None
    summary: str = ""
    account: str = ""


class ArticleFilter:
    """文章筛选器"""

    def __init__(self, days: int | None = None, from_date: datetime | None = None,
                 to_date: datetime | None = None) -> None:
        self.days = days
        self.from_date = from_date
        self.to_date = to_date

    def time_match(self, article: ArticleInfo) -> bool:
        """判断文章是否在时间范围内"""
        if article.publish_time is None:
            return True  # 无法判断时间时默认通过

        if self.days is not None:
            cutoff = datetime.now() - timedelta(days=self.days)
            return article.publish_time >= cutoff

        if self.from_date and article.publish_time < self.from_date:
            return False
        if self.to_date and article.publish_time > self.to_date:
            return False

        return True

    def topic_match(self, article: ArticleInfo, keywords: list[str]) -> bool:
        """判断文章是否匹配主题关键词"""
        if not keywords:
            return True
        text = f"{article.title} {article.summary}".lower()
        return any(kw.lower() in text for kw in keywords)

    def filter(self, articles: list[ArticleInfo], keywords: list[str]) -> list[ArticleInfo]:
        """综合筛选：先时间后主题"""
        result = []
        for art in articles:
            if not self.time_match(art):
                continue
            if not self.topic_match(art, keywords):
                continue
            result.append(art)
        return result


def parse_wechat_time(time_str: str) -> datetime | None:
    """解析微信/搜狗的时间字符串"""
    if not time_str:
        return None

    time_str = time_str.strip()

    # 尝试多种格式
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%Y年%m月%d日",
        "%m月%d日",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(time_str, fmt)
            # 如果是没年份的，假设是今年
            if fmt == "%m月%d日":
                dt = dt.replace(year=datetime.now().year)
            return dt
        except ValueError:
            continue

    # 尝试提取相对时间，如 "3天前", "昨天", "今天"
    if "今天" in time_str:
        return datetime.now()
    if "昨天" in time_str:
        return datetime.now() - timedelta(days=1)
    if "前天" in time_str:
        return datetime.now() - timedelta(days=2)

    match = re.search(r'(\d+)\s*天前', time_str)
    if match:
        return datetime.now() - timedelta(days=int(match.group(1)))

    match = re.search(r'(\d+)\s*小时前', time_str)
    if match:
        return datetime.now() - timedelta(hours=int(match.group(1)))

    return None
