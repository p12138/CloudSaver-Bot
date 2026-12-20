"""配置加载。

约定：
- 凭证只放在 config.json（已被 .gitignore 排除），或同名环境变量里。
- 环境变量优先级高于文件，便于在 NAS 上用 docker/systemd 注入。
"""

from __future__ import annotations

import errno
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from csw.clean import norm_path


@dataclass
class SearchConfig:
    sources: list[str] = field(default_factory=lambda: ["pansou"])
    pansou_base_url: str = ""
    pansou_timeout: int = 20
    pansou_refresh: bool = False
    quark_cookie: str = ""
    # text：海报图 + 文字列表（手机上更好读）；card：一图流卡片墙
    reply_style: str = "text"
    # 自定义资源站：[{"name": 名称, "url_template": "https://.../{keyword}", "enabled": bool}]
    external_sources: list[dict] = field(default_factory=list)
    # 内置搜索（免配置）：默认开，PanSou 挂掉后自动兜底
    builtin_enabled: bool = True


@dataclass
class SaveConfig:
    """转存配置：quark 直连夸克。"""

    max_wait: int = 90
    batch_size: int = 50
    max_depth: int = 3


@dataclass
class MediaConfig:
    """媒体源凭证：豆瓣 Cookie、TMDB v3 API Key 与想看清单用户ID，默认空由用户自填。"""
    douban_cookie: str = ""
    tmdb_api_key: str = ""
    # 豆瓣想看清单订阅：纯数字用户ID列表，免登录抓 movie.douban.com/people/{id}/wish
    douban_wish_users: list[str] = field(default_factory=list)


@dataclass
class WebDAVConfig:
    # 夸克网盘 → WebDAV：账号密码复用 CloudSaver 登录态，不单独存。
    enabled: bool = False       # 服务是否开机自启
    port: int = 5246            # 转发端口
    host: str = ""              # 手动覆盖局域网地址；留空自动检测
    transcode_302: bool = False # 302 转码加速开关（卡顿视频用；开则 302 到夸克TV转码流）
    tv_refresh_token: str = ""  # 夸克TV 刷新令牌（扫码授权后写入）
    tv_device_id: str = ""      # 夸克TV 设备 ID


@dataclass
class CloudSaverConfig:
    enabled: bool = False
    base_url: str = ""
    username: str = ""
    password: str = ""


@dataclass
class NotifyConfig:
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    umo: str = ""


@dataclass
class WatchItem:
    keyword: str = ""
    save_path: str = ""
    source: str = "auto"  # auto | pansou（auto 跟随 search.sources）
    max_new_per_run: int = 3
    enabled: bool = True
    mode: str = "keyword"  # keyword：按关键词搜片；share：盯一个分享链接
    share_url: str = ""


WATCH_MODES = ("keyword", "share")


def parse_watch_item(raw: dict) -> WatchItem:
    """把 config.json 里的一条追更项归一成 WatchItem。

    mode 只认 keyword/share，其余降级为 keyword；share 模式缺分享链接时
    也降级为 keyword，避免定时任务每轮都报错。source 缺省为 auto。
    """
    mode = str(raw.get("mode") or "keyword").strip().lower()
    if mode not in WATCH_MODES:
        mode = "keyword"
    share_url = str(raw.get("share_url") or "").strip()
    if mode == "share" and not share_url:
        mode = "keyword"
    return WatchItem(
        keyword=str(raw.get("keyword") or "").strip(),
        save_path=str(raw.get("save_path") or "").rstrip("/"),
        source=str(raw.get("source") or "auto").strip().lower() or "auto",
        max_new_per_run=max(0, int(raw.get("max_new_per_run") or 3)),
        enabled=bool(raw.get("enabled", True)),
        mode=mode,
        share_url=share_url,
    )


@dataclass
class FilterConfig:
    """搜索结果的清洗规则。

    PanSou 这类聚合源的搜索是泛匹配：搜「赘婿」会返回上千条影视资源，
    只有一部分标题真的含这个词，而且同一部剧会被多个频道重复收录成
    上百个不同链接。不先过滤就去建任务，会瞬间把 qas 灌满。
    """

    require_title_match: bool = True
    max_age_days: int = 60
    dedupe_by_title: bool = True


@dataclass
class WatchConfig:
    task_enddate_days: int = 30
    state_file: str = "data/state.json"
    items: list[WatchItem] = field(default_factory=list)


@dataclass
class ManageConfig:
    enabled: bool = True
    roots: list[str] = field(default_factory=lambda: ["/来自：分享/影视"])
    max_files_per_run: int = 3000
    scan_workers: int = 8
    delete_workers: int = 8
    state_ttl_seconds: int = 600
    max_ops_per_run: int = 50
    ops_preview_ttl: int = 300


@dataclass
class ImConfig:
    enabled: bool = False
    provider: str = "ilink"
    base_url: str = "https://ilinkai.weixin.qq.com"
    accounts_file: str = "data/im_accounts.json"
    bot_type: int = 3
    allow_from: list[str] = field(default_factory=list)


@dataclass
class LlmConfig:
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    max_tool_rounds: int = 4


@dataclass
class AppConfig:
    search: SearchConfig = field(default_factory=SearchConfig)
    save: SaveConfig = field(default_factory=SaveConfig)
    cloudsaver: CloudSaverConfig = field(default_factory=CloudSaverConfig)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    watch: WatchConfig = field(default_factory=WatchConfig)
    filter: FilterConfig = field(default_factory=FilterConfig)
    manage: ManageConfig = field(default_factory=ManageConfig)
    im: ImConfig = field(default_factory=ImConfig)
    llm: LlmConfig = field(default_factory=LlmConfig)
    media: MediaConfig = field(default_factory=MediaConfig)
    webdav: WebDAVConfig = field(default_factory=WebDAVConfig)
    source_path: str = ""

    @classmethod
    def load(cls, path: str | Path = "config.json") -> "AppConfig":
        raw_path = Path(path)
        data: dict = {}
        if raw_path.exists():
            data = json.loads(raw_path.read_text(encoding="utf-8"))
        elif raw_path.name != "config.json":
            # 显式指定了别的文件却不存在，直接报错，避免静默用默认值跑起来
            raise FileNotFoundError(f"配置文件不存在: {raw_path}")

        cs_raw = data.get("cloudsaver") or {}
        nt_raw = data.get("notify") or {}
        watch_raw = data.get("watch") or {}
        filter_raw = data.get("filter") or {}
        manage_raw = data.get("manage") or {}
        im_raw = data.get("im") or {}
        search_raw = data.get("search") or {}
        save_raw = data.get("save") or {}
        llm_raw = data.get("llm") or {}
        media_raw = data.get("media") or {}
        webdav_raw = data.get("webdav") or {}
        valid_sources = ("pansou", "cloudsaver", "builtin")
        search_sources = list(dict.fromkeys(
            str(value).strip().lower() for value in (search_raw.get("sources") or ["pansou"])
            if str(value).strip().lower() in valid_sources
        )) or ["pansou"]
        roots = list(dict.fromkeys(norm_path(p) for p in (manage_raw.get("roots") or ManageConfig().roots) if str(p).strip()))
        reply_style = str(search_raw.get("reply_style") or "text").strip().lower()
        if reply_style not in ("text", "card"):
            reply_style = "text"
        cfg = cls(
            search=SearchConfig(
                sources=search_sources,
                pansou_base_url=(search_raw.get("pansou_base_url") or "https://so.252035.xyz").rstrip("/"),
                pansou_timeout=max(5, int(search_raw.get("pansou_timeout") or 20)),
                pansou_refresh=bool(search_raw.get("pansou_refresh", False)),
                quark_cookie=search_raw.get("quark_cookie") or "",
                reply_style=reply_style,
                external_sources=[
                    src for src in (search_raw.get("external_sources") or [])
                    if isinstance(src, dict) and src.get("url_template") and "{keyword}" in str(src.get("url_template"))
                ],
                builtin_enabled=bool(search_raw.get("builtin_enabled", True)),
            ),
            save=SaveConfig(
                max_wait=max(10, int(save_raw.get("max_wait") or 90)),
                batch_size=max(1, min(100, int(save_raw.get("batch_size") or 50))),
                max_depth=max(0, min(5, int(save_raw.get("max_depth") if save_raw.get("max_depth") is not None else 3))),
            ),
            cloudsaver=CloudSaverConfig(
                enabled=bool(cs_raw.get("enabled")),
                base_url=(cs_raw.get("base_url") or "").rstrip("/"),
                username=cs_raw.get("username") or "",
                password=cs_raw.get("password") or "",
            ),
            notify=NotifyConfig(
                enabled=bool(nt_raw.get("enabled")),
                base_url=(nt_raw.get("base_url") or "").rstrip("/"),
                api_key=nt_raw.get("api_key") or "",
                umo=nt_raw.get("umo") or "",
            ),
            watch=WatchConfig(
                task_enddate_days=int(watch_raw.get("task_enddate_days") or 30),
                state_file=watch_raw.get("state_file") or "data/state.json",
                items=[
                    parse_watch_item(it)
                    for it in (watch_raw.get("items") or [])
                    if (it.get("keyword") or "").strip()
                ],
            ),
            filter=FilterConfig(
                require_title_match=bool(filter_raw.get("require_title_match", True)),
                max_age_days=int(filter_raw.get("max_age_days") or 60),
                dedupe_by_title=bool(filter_raw.get("dedupe_by_title", True)),
            ),
            manage=ManageConfig(
                enabled=bool(manage_raw.get("enabled", True)), roots=roots,
                max_files_per_run=max(1, int(manage_raw.get("max_files_per_run") or 3000)),
                scan_workers=max(1, int(manage_raw.get("scan_workers") or 8)),
                delete_workers=max(1, int(manage_raw.get("delete_workers") or 8)),
                state_ttl_seconds=max(1, int(manage_raw.get("state_ttl_seconds") or 600)),
                max_ops_per_run=max(1, int(manage_raw.get("max_ops_per_run") or 50)),
                ops_preview_ttl=max(1, int(manage_raw.get("ops_preview_ttl") or 300)),
            ),
            im=ImConfig(
                enabled=bool(im_raw.get("enabled", False)),
                provider=str(im_raw.get("provider") or "ilink"),
                base_url=(im_raw.get("base_url") or "https://ilinkai.weixin.qq.com").rstrip("/"),
                accounts_file=im_raw.get("accounts_file") or "data/im_accounts.json",
                bot_type=int(im_raw.get("bot_type") or 3),
                allow_from=[str(value) for value in (im_raw.get("allow_from") or []) if str(value).strip()],
            ),
            llm=LlmConfig(
                enabled=bool(llm_raw.get("enabled", False)),
                base_url=str(llm_raw.get("base_url") or "").strip().rstrip("/"),
                api_key=str(llm_raw.get("api_key") or "").strip(),
                model=str(llm_raw.get("model") or "").strip(),
                max_tool_rounds=max(1, int(llm_raw.get("max_tool_rounds") or 4)),
            ),
            media=MediaConfig(
                douban_cookie=str(media_raw.get("douban_cookie") or "").strip(),
                tmdb_api_key=str(media_raw.get("tmdb_api_key") or "").strip(),
                douban_wish_users=[
                    str(uid).strip() for uid in (media_raw.get("douban_wish_users") or [])
                    if str(uid).strip().isdigit()
                ],
            ),
            webdav=WebDAVConfig(
                enabled=bool(webdav_raw.get("enabled", False)),
                port=max(1, min(65535, int(webdav_raw.get("port") or 5246))),
                host=str(webdav_raw.get("host") or "").strip(),
                transcode_302=bool(webdav_raw.get("transcode_302", False)),
                tv_refresh_token=str(webdav_raw.get("tv_refresh_token") or ""),
                tv_device_id=str(webdav_raw.get("tv_device_id") or ""),
            ),
            source_path=str(raw_path),
        )
        if cfg.llm.base_url and not cfg.llm.base_url.endswith("/v1"):
            cfg.llm.base_url += "/v1"
        cfg._apply_env()
        return cfg

    def _apply_env(self) -> None:
        """环境变量覆盖，只处理凭证类字段，避免配置被意外整体替换。"""
        if v := os.environ.get("PANSOU_BASE_URL"):
            self.search.pansou_base_url = v.rstrip("/")
        if v := os.environ.get("QUARK_COOKIE"):
            self.search.quark_cookie = v
        if v := os.environ.get("CLOUDSAVER_PASSWORD"):
            self.cloudsaver.password = v
        if v := os.environ.get("ASTRBOT_API_KEY"):
            self.notify.api_key = v
        if v := os.environ.get("ASTRBOT_UMO"):
            self.notify.umo = v
        if v := os.environ.get("LLM_BASE_URL"):
            self.llm.base_url = v.strip().rstrip("/")
            if self.llm.base_url and not self.llm.base_url.endswith("/v1"):
                self.llm.base_url += "/v1"
        if v := os.environ.get("LLM_API_KEY"):
            self.llm.api_key = v
        if v := os.environ.get("LLM_MODEL"):
            self.llm.model = v
        if v := os.environ.get("TMDB_API_KEY"):
            self.media.tmdb_api_key = v
        if v := os.environ.get("DOUBAN_COOKIE"):
            self.media.douban_cookie = v

    @property
    def path(self) -> Path:
        return Path(self.source_path or "config.json")

    def atomic_save(self) -> None:
        """Write the full config atomically with NAS-friendly permissions.

        Docker 单文件 bind-mount 的 config.json 是挂载点，os.replace() 覆盖
        会触发 EBUSY；此时退化为原地覆写（保留 inode），与
        deploy/update-cookie.py 的 write_in_place 同策略。
        """
        target = self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.to_dict(), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.chmod(tmp, 0o664)
            except OSError:
                pass
            try:
                os.replace(tmp, target)
            except OSError as exc:
                if exc.errno != errno.EBUSY:
                    raise
                # target 是 bind-mount 挂载点，无法 rename 覆盖；原地覆写保留 inode。
                with open(tmp, "rb") as src:
                    payload = src.read()
                with open(target, "r+b") as fh:
                    fh.write(payload)
                    fh.truncate()
                    fh.flush()
                    os.fsync(fh.fileno())
                os.unlink(tmp)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def to_dict(self) -> dict:
        return {
            "search": asdict(self.search),
            "save": asdict(self.save),
            "cloudsaver": asdict(self.cloudsaver),
            "notify": asdict(self.notify),
            "watch": {**asdict(self.watch), "items": [asdict(item) for item in self.watch.items]},
            "filter": asdict(self.filter),
            "manage": asdict(self.manage),
            "im": asdict(self.im),
            "llm": asdict(self.llm),
            "media": asdict(self.media),
            "webdav": asdict(self.webdav),
        }

    def apply_runtime_overrides(self, quark_cookie: str = "", pansou_base_url: str = "") -> None:
        """宿主 UI 里填的值（AstrBot 插件配置）覆盖配置文件；留空则沿用文件里的值。"""
        quark_cookie = (quark_cookie or "").strip()
        if quark_cookie:
            self.search.quark_cookie = quark_cookie
        pansou_base_url = (pansou_base_url or "").strip().rstrip("/")
        if pansou_base_url:
            self.search.pansou_base_url = pansou_base_url

    def masked(self) -> dict:
        """给日志用的脱敏视图，永不打印完整凭证。"""

        def mask(value: str, keep: int = 4) -> str:
            if not value:
                return "(未设置)"
            if len(value) <= keep * 2:
                return "***"
            return f"{value[:keep]}...{value[-keep:]}"

        return {
            "配置文件": self.source_path,
            "搜索": f"sources={self.search.sources} pansou={self.search.pansou_base_url or '(未设置)'} cookie={mask(self.search.quark_cookie, 6)}",
            "转存": f"等待上限={self.save.max_wait}s 批次={self.save.batch_size} 深度={self.save.max_depth}",
            "cloudsaver": f"enabled={self.cloudsaver.enabled} "
            f"{self.cloudsaver.base_url or '(未设置)'} "
            f"user={self.cloudsaver.username or '(未设置)'} "
            f"password={mask(self.cloudsaver.password, 2)}",
            "notify": f"enabled={self.notify.enabled} "
            f"{self.notify.base_url or '(未设置)'} key={mask(self.notify.api_key, 6)} "
            f"umo={self.notify.umo or '(未设置)'}",
            "监听项": len([it for it in self.watch.items if it.enabled]),
            "网盘管理": f"enabled={self.manage.enabled} roots={self.manage.roots}",
            "im": f"enabled={self.im.enabled} provider={self.im.provider} "
                  f"accounts_file={self.im.accounts_file} allow_from={self.im.allow_from}",
            "llm": f"enabled={self.llm.enabled} base_url={self.llm.base_url or '(未设置)'} "
                   f"model={self.llm.model or '(未设置)'} api_key={mask(self.llm.api_key, 4)} "
                   f"max_tool_rounds={self.llm.max_tool_rounds}",
            "媒体源": f"douban_cookie={mask(self.media.douban_cookie, 6)} "
                   f"tmdb_api_key={mask(self.media.tmdb_api_key, 4)} "
                   f"wish_users={self.media.douban_wish_users}",
        }