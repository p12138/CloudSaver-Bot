"""统一的资源条目模型：无论来自 qas 搜索还是 CloudSaver 搜索，都归一成这个结构。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ResourceItem:
    """一条搜索命中的资源。

    uid 是去重主键。夸克分享链接带 ?pwd= 时同一个分享会是不同字符串，
    所以必须用分享码（pwd_id）而不是完整 URL 做去重。
    """

    uid: str
    url: str
    title: str = ""
    source: str = ""
    channel: str = ""
    published: str = ""
    extra: dict = field(default_factory=dict)

    def summary(self) -> str:
        parts = [self.title or "(无标题)"]
        if self.source:
            parts.append(f"[{self.source}]")
        if self.published:
            parts.append(self.published)
        return " ".join(parts)
