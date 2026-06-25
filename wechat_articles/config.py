"""主题配置管理"""

from pathlib import Path
from typing import Any

import yaml


DEFAULT_TOPICS_PATH = Path(__file__).parent.parent / "topics.yaml"


class TopicConfig:
    """加载和管理主题配置"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DEFAULT_TOPICS_PATH
        self._topics: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            raise FileNotFoundError(f"主题配置文件不存在: {self.path}")
        with open(self.path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        self._topics = data.get("topics", {})

    @property
    def topic_names(self) -> list[str]:
        """返回所有主题名称（排除未分类）"""
        return [name for name in self._topics.keys() if name != "未分类"]

    def get_keywords(self, topic_name: str) -> list[str]:
        """获取某个主题的关键词列表"""
        return self._topics.get(topic_name, {}).get("keywords", [])

    def get_accounts(self, topic_name: str) -> list[str]:
        """获取某个主题关联的公众号列表"""
        return self._topics.get(topic_name, {}).get("accounts", [])

    def match_topic(self, text: str, topic_name: str) -> bool:
        """判断文本是否匹配某个主题的关键词"""
        keywords = self.get_keywords(topic_name)
        if not keywords:
            return False
        text_lower = text.lower()
        return any(kw.lower() in text_lower for kw in keywords)

    def classify(self, text: str) -> list[str]:
        """对文本进行主题分类，返回匹配的所有主题名称"""
        matched = []
        for name in self.topic_names:
            if self.match_topic(text, name):
                matched.append(name)
        return matched if matched else ["未分类"]

    def get_all_keywords(self) -> list[str]:
        """获取所有主题的所有关键词（用于全部主题模式）"""
        all_kws = []
        for name in self.topic_names:
            all_kws.extend(self.get_keywords(name))
        return list(set(all_kws))
