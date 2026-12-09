# -*- coding: utf-8 -*-
import asyncio
import inspect
import unittest
from types import SimpleNamespace

from csw.config import parse_watch_item
from csw.follow import follow_share


class DummyCfg:
    def __getattr__(self, name):
        if name == 'save':
            return SimpleNamespace(max_wait=1, batch_size=1, max_depth=1)
        return None

    def get(self, name, default=None):
        return default


class SaveResult:
    def __init__(self, added=0, pending=None):
        self.added = added
        self.pending = list(pending or [])

    def summary(self):
        return '新增 %d 个文件' % self.added


def make_saver_class(added=0, pending=None, error=None):
    class _Saver:
        def __init__(self, cookie):
            self.cookie = cookie
            self.calls = []

        def save(self, *args, **kwargs):
            self.calls.append({'args': args, 'kwargs': kwargs})
            if error is not None:
                raise error
            return SaveResult(added, pending)

    return _Saver


def _call_follow(cfg, mods, watch, saver=None):
    if saver is not None:
        result = follow_share(cfg, mods, watch, saver=saver)
    else:
        result = follow_share(cfg, mods, watch)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    return result


class FollowShareTests(unittest.TestCase):
    def _watch(self, **overrides):
        base = {
            'keyword': '示例',
            'mode': 'share',
            'share_url': 'https://pan.quark.cn/s/abc',
            'save_path': '/tmp',
            'enabled': True,
        }
        base.update(overrides)
        watch = parse_watch_item(base)
        self.assertIsNotNone(watch)
        return watch

    def test_success_creates(self):
        saver_cls = make_saver_class(added=2)
        mods = {
            'quark_cookie': lambda cfg, m: 'cookie',
            'QuarkSaver': saver_cls,
        }
        status, note = _call_follow(DummyCfg(), mods, self._watch())
        self.assertEqual(status, 'created')
        self.assertEqual(note, '新增 2 个文件')

    def test_no_new_skipped(self):
        saver_cls = make_saver_class(added=0)
        mods = {
            'quark_cookie': lambda cfg, m: 'cookie',
            'QuarkSaver': saver_cls,
        }
        status, note = _call_follow(DummyCfg(), mods, self._watch())
        self.assertEqual(status, 'skipped')
        self.assertEqual(note, '已是最新，无新增文件')

    def test_empty_cookie_failed(self):
        saver_cls = make_saver_class(added=1)
        mods = {
            'quark_cookie': lambda cfg, m: '',
            'QuarkSaver': saver_cls,
        }
        status, note = _call_follow(DummyCfg(), mods, self._watch())
        self.assertEqual(status, 'failed')
        self.assertTrue(note)

    def test_missing_share_url_failed(self):
        watch = self._watch()
        watch.share_url = ''
        saver = make_saver_class(added=1)('cookie')
        status, note = _call_follow(DummyCfg(), {}, watch, saver=saver)
        self.assertEqual(status, 'failed')
        self.assertEqual(note, '分享链接为空')

    def test_save_exception_failed(self):
        saver_cls = make_saver_class(error=RuntimeError('boom'))
        mods = {
            'quark_cookie': lambda cfg, m: 'cookie',
            'QuarkSaver': saver_cls,
        }
        status, note = _call_follow(DummyCfg(), mods, self._watch())
        self.assertEqual(status, 'failed')
        self.assertIn('boom', str(note))

    def test_saver_param_skips_cookie(self):
        saver = make_saver_class(added=3)('cookie')

        def boom(cfg, mods):
            raise AssertionError('should not fetch cookie')

        mods = {'quark_cookie': boom}
        status, note = _call_follow(DummyCfg(), mods, self._watch(), saver=saver)
        self.assertEqual(status, 'created')
        self.assertEqual(note, '新增 3 个文件')


class ParseWatchItemTests(unittest.TestCase):
    def test_share_item(self):
        watch = parse_watch_item({
            'keyword': 'x',
            'mode': 'share',
            'share_url': 'https://pan.quark.cn/s/abc',
            'save_path': '/tmp',
            'enabled': True,
        })
        self.assertIsNotNone(watch)
        self.assertEqual(watch.mode, 'share')
        self.assertEqual(watch.share_url, 'https://pan.quark.cn/s/abc')

    def test_invalid_mode_degrades(self):
        watch = parse_watch_item({
            'keyword': 'x',
            'mode': 'bogus',
            'save_path': '/tmp',
            'enabled': True,
        })
        self.assertIsNotNone(watch)
        self.assertEqual(watch.mode, 'keyword')

    def test_share_missing_url_degrades(self):
        watch = parse_watch_item({
            'keyword': 'x',
            'mode': 'share',
            'share_url': '',
            'save_path': '/tmp',
            'enabled': True,
        })
        self.assertIsNotNone(watch)
        self.assertEqual(watch.mode, 'keyword')

    def test_default_keyword(self):
        watch = parse_watch_item({
            'keyword': 'x',
            'save_path': '/tmp',
            'enabled': True,
        })
        self.assertIsNotNone(watch)
        self.assertEqual(watch.mode, 'keyword')


if __name__ == '__main__':
    unittest.main()
