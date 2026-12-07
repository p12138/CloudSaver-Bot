import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from csw.config import AppConfig, SearchConfig, QasConfig, CloudSaverConfig
from csw.models import ResourceItem
from csw.search_service import SearchError, SearchService, build_sources, quark_cookie


def item(uid, published):
    return ResourceItem(uid=uid, url=f"https://example/{uid}", title=uid, published=published)


class StubClient:
    def __init__(self, items=None, error=None):
        self.items = items or []
        self.error = error
        self.calls = []

    def search(self, keyword, **kwargs):
        self.calls.append((keyword, kwargs))
        if self.error:
            raise self.error
        return self.items


class ClientFactory:
    def __init__(self, instance):
        self.instance = instance
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.instance


def make_config(sources=("pansou",), pansou_url="http://pansou", qas_url="", qas_token="", cs_enabled=False, cs_url=""):
    return AppConfig(
        search=SearchConfig(sources=list(sources), pansou_base_url=pansou_url),
        qas=QasConfig(base_url=qas_url, token=qas_token),
        cloudsaver=CloudSaverConfig(enabled=cs_enabled, base_url=cs_url),
    )


class SearchServiceTests(unittest.TestCase):
    def test_default_source_is_pansou(self):
        client = StubClient([item("a", "2026-01-01")])
        config = make_config()
        service = SearchService(config, {"PanSouClient": ClientFactory(client)})
        self.assertEqual(service.search("term"), [client.items[0]])
        self.assertEqual(client.calls[0][0], "term")

    def test_multiple_sources_sort_and_dedupe(self):
        newest, duplicate = item("same", "2026-03-01"), item("same", "2026-01-01")
        middle, blank = item("middle", "2026-02-01"), item("blank", "")
        pan, cloud = StubClient([duplicate, blank]), StubClient([newest, middle])
        config = make_config(("pansou", "cloudsaver"), cs_enabled=True, cs_url="http://cs")
        mods = {"PanSouClient": ClientFactory(pan), "CloudSaverClient": ClientFactory(cloud)}
        result = SearchService(config, mods).search("term")
        self.assertEqual([x.uid for x in result], ["same", "middle", "blank"])
        self.assertEqual(result[0], newest)

    def test_explicit_source_uses_only_one(self):
        pan, cloud = StubClient([item("p", "")]), StubClient([item("c", "")])
        config = make_config(("pansou", "cloudsaver"), cs_enabled=True, cs_url="http://cs")
        service = SearchService(config, {"PanSouClient": ClientFactory(pan), "CloudSaverClient": ClientFactory(cloud)})
        self.assertEqual([x.uid for x in service.search("x", "cloudsaver")], ["c"])
        self.assertEqual(pan.calls, [])

    def test_one_source_failure_keeps_other_and_logs_warning(self):
        pan = StubClient(error=RuntimeError("down"))
        cloud = StubClient([item("ok", "")])
        config = make_config(("pansou", "cloudsaver"), cs_enabled=True, cs_url="http://cs")
        service = SearchService(config, {"PanSouClient": ClientFactory(pan), "CloudSaverClient": ClientFactory(cloud)})
        with self.assertLogs("csw.search_service", level="WARNING") as captured:
            result = service.search("x")
        self.assertEqual([x.uid for x in result], ["ok"])
        self.assertIn("pansou", captured.output[0])

    def test_all_failures_name_each_source(self):
        pan, cloud = StubClient(error=RuntimeError("offline")), StubClient(error=RuntimeError("busy"))
        config = make_config(("pansou", "cloudsaver"), cs_enabled=True, cs_url="http://cs")
        service = SearchService(config, {"PanSouClient": ClientFactory(pan), "CloudSaverClient": ClientFactory(cloud)})
        with self.assertRaises(SearchError) as caught:
            service.search("x")
        self.assertIn("pansou(offline)", str(caught.exception))
        self.assertIn("cloudsaver(busy)", str(caught.exception))

    def test_no_available_sources_error(self):
        config = make_config((), pansou_url="")
        service = SearchService(config, {})
        with self.assertRaisesRegex(SearchError, "没有可用的搜索源"):
            service.search("x")

    def test_unconfigured_qas_not_built(self):
        config = make_config(pansou_url="")
        mods = {"QasClient": ClientFactory(StubClient())}
        self.assertEqual(build_sources(config, mods), {})

    def test_disabled_cloudsaver_not_built(self):
        config = make_config(pansou_url="", cs_enabled=False, cs_url="http://cs")
        factory = ClientFactory(StubClient())
        self.assertNotIn("cloudsaver", build_sources(config, {"CloudSaverClient": factory}))
        self.assertEqual(factory.calls, [])

    def test_cookie_config_has_priority(self):
        config = make_config()
        config.search.quark_cookie = "manual-cookie"
        factory = ClientFactory(StubClient())
        self.assertEqual(quark_cookie(config, {"QasClient": factory}), "manual-cookie")
        self.assertEqual(factory.calls, [])

    def test_cookie_falls_back_to_qas(self):
        config = make_config(qas_url="http://qas", qas_token="token")

        class QasStub:
            def __init__(self, *args):
                pass

            def quark_cookie(self):
                return "qas-cookie"

        self.assertEqual(quark_cookie(config, {"QasClient": QasStub}), "qas-cookie")

    def test_unconfigured_explicit_source_has_no_sources_error(self):
        service = SearchService(make_config(pansou_url=""), {})
        with self.assertRaisesRegex(SearchError, "没有可用的搜索源"):
            service.search("x", "pansou")


if __name__ == "__main__":
    unittest.main()
