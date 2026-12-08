"""Shared runtime module assembly for framework adapters."""

from __future__ import annotations

import importlib
from pathlib import Path


def build_mods(root: Path, extras: dict | None = None) -> dict:
    qas = importlib.import_module("csw.qas")
    pansou = importlib.import_module("csw.pansou")
    search_service = importlib.import_module("csw.search_service")
    cloudsaver = importlib.import_module("csw.cloudsaver")
    douban = importlib.import_module("csw.douban")
    rank = importlib.import_module("csw.rank")
    labels = importlib.import_module("csw.labels")
    card = importlib.import_module("csw.card")
    quark_share = importlib.import_module("csw.quark_share")
    quark_save = importlib.import_module("csw.quark_save")
    paging = importlib.import_module("csw.paging")
    dedupe = importlib.import_module("csw.dedupe")
    netdisk = importlib.import_module("csw.netdisk")
    clean = importlib.import_module("csw.clean")
    drive = importlib.import_module("csw.quark_drive")
    ops = importlib.import_module("csw.ops")
    store = importlib.import_module("csw.store")
    utils = importlib.import_module("csw.utils")
    manifest = importlib.import_module("csw.manifest")
    managelog = importlib.import_module("csw.managelog")
    mods = {
        "AppConfig": importlib.import_module("csw.config").AppConfig,
        "QasClient": qas.QasClient, "QasError": qas.QasError,
        "PanSouClient": pansou.PanSouClient, "PanSouError": pansou.PanSouError,
        "SearchService": search_service.SearchService, "SearchError": search_service.SearchError,
        "quark_cookie": search_service.quark_cookie,
        "CloudSaverClient": cloudsaver.CloudSaverClient, "CloudSaverError": cloudsaver.CloudSaverError,
        "DoubanClient": douban.DoubanClient, "rank_items": rank.rank_items, "score_title": rank.score_title,
        "QuarkShareProbe": quark_share.QuarkShareProbe, "ShareInfo": quark_share.ShareInfo,
        "QuarkSaver": quark_save.QuarkSaver, "SaveError": quark_save.SaveError,
        "SaveResult": quark_save.SaveResult,
        "Card": card.Card, "render_grid": card.render_grid, "render_sheet": card.render_sheet,
        "resolve_tags": labels.resolve_tags, "card_meta": labels.card_meta, "card_note": labels.card_note,
        "format_size": labels.format_size, "episode_count": labels.episode_count,
        "PAGE_SIZE": paging.PAGE_SIZE, "note_for": paging.note_for, "page_entries": paging.page_entries,
        "merge_pairs": dedupe.merge_pairs, "NetdiskClient": netdisk.NetdiskClient,
        "NetdiskError": netdisk.NetdiskError, "Entry": netdisk.Entry, "is_junk": clean.is_junk,
        "filter_junk": clean.filter_junk, "parse_clean_ext": clean.parse_clean_ext,
        "parse_clean_depth": clean.parse_clean_depth, "filter_by_depth": clean.filter_by_depth,
        "estimate_delete_seconds": clean.estimate_delete_seconds, "eta_text": clean.eta_text,
        "summarize": clean.summarize, "top_dirs": clean.top_dirs, "is_within": clean.is_within,
        "norm_path": clean.norm_path, "QuarkDrive": drive.QuarkDrive, "DriveError": drive.DriveError,
        "DriveItem": drive.DriveItem, "parse_move": ops.parse_move, "parse_rename": ops.parse_rename,
        "is_index": ops.is_index, "pick_indices": ops.pick_indices, "fmt_size": ops.fmt_size,
        "match_root": ops.match_root, "group_files": ops.group_files, "is_episode_name": ops.is_episode_name,
        "parse_page_command": paging.parse_page_command, "directory_total_pages": paging.directory_total_pages,
        "directory_page_entries": paging.directory_page_entries, "DIR_PAGE_SIZE": paging.DIR_PAGE_SIZE,
        "total_pages": paging.total_pages, "StateStore": store.StateStore, "state_lock": store.state_lock,
        "is_new_resource": store.is_new_resource, "sanitize_name": utils.sanitize_name,
        "display_title": utils.display_title, "short_title": utils.short_title, "extract_uid": utils.extract_uid,
        "ManifestStore": manifest.ManifestStore, "manifest_root": Path(root) / "data" / "manifests",
        "manage_log": lambda **row: managelog.log_manage(root, **row),
    }
    mods.update(extras or {})
    return mods
