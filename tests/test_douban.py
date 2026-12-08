import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from csw.douban import DoubanClient, clean_title, poster_candidates, poster_variants


class DoubanClientTests(unittest.TestCase):
    def test_poster_candidates_rotates_img9(self):
        url = "https://img9.doubanio.com/view/photo/x.jpg"
        self.assertEqual(poster_candidates(url), [
            "https://img1.doubanio.com/view/photo/x.jpg",
            "https://img2.doubanio.com/view/photo/x.jpg",
            "https://img3.doubanio.com/view/photo/x.jpg",
            url,
        ])

    def test_poster_candidates_deduplicates_img1(self):
        candidates = poster_candidates("https://img1.doubanio.com/view/photo/x.jpg")
        self.assertEqual(len(candidates), 3)
        self.assertEqual(candidates.count("https://img1.doubanio.com/view/photo/x.jpg"), 1)

    def test_poster_candidates_leaves_other_hosts_unchanged(self):
        url = "https://example.com/a.jpg"
        self.assertEqual(poster_candidates(url), [url])

    def test_download_poster_cache_key_has_version_prefix(self):
        import hashlib

        url = "https://img9.doubanio.com/view/photo/x.jpg?size=large"
        payload = b"\xff\xd8" + b"z" * 2048
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.side_effect = [
                Mock(status_code=200, content=b"<html>challenge</html>",
                     headers={"Content-Type": "text/html"}),
                Mock(status_code=200, content=payload, headers={"Content-Type": "image/jpeg"}),
            ]
            path = DoubanClient().download_poster(url, cache_dir=tmp)
            expected_name = hashlib.md5(("v2:" + url).encode("utf-8")).hexdigest()[:16] + ".jpg"
            self.assertEqual(Path(path).name, expected_name)
            self.assertEqual(Path(path).read_bytes(), payload)
            self.assertEqual(get.call_count, 2)
            self.assertIn("https://img1.doubanio.com/", get.call_args_list[0].args[0])

    def test_download_poster_ignores_legacy_cache(self):
        import hashlib

        url = "https://img9.doubanio.com/view/photo/s_ratio_poster/public/p1.jpg"
        legacy_name = hashlib.md5(url.encode("utf-8")).hexdigest()[:16] + ".jpg"
        payload = b"\xff\xd8" + b"q" * 2048
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            (Path(tmp) / legacy_name).write_bytes(b"old")
            get.return_value = Mock(
                status_code=200, content=payload, headers={"Content-Type": "image/jpeg"}
            )
            path = DoubanClient().download_poster(url, cache_dir=tmp)
            self.assertEqual(get.call_count, 1)
            self.assertIsNotNone(path)
            self.assertNotEqual(os.path.basename(path), legacy_name)

    @patch("csw.douban.requests.get")
    def test_search_parses_results_and_limit(self, get):
        get.return_value = Mock(status_code=200, json=lambda: [
            {"title": "流浪地球", "img": "poster.jpg", "sub_title": "The Wandering Earth",
             "year": "2019", "id": "123", "type": "movie"},
            {"title": "第二部", "id": "456", "type": "movie"},
        ])
        results = DoubanClient().search("流浪地球", limit=1)
        self.assertEqual(results, [{
            "title": "流浪地球", "img": "poster.jpg", "sub_title": "The Wandering Earth",
            "year": "2019", "id": "123", "type": "movie",
        }])
        self.assertEqual(get.call_args.kwargs["headers"]["Referer"], "https://movie.douban.com/")

    @patch("csw.douban.requests.get", side_effect=requests.RequestException("offline"))
    def test_search_request_error_returns_empty(self, _get):
        self.assertEqual(DoubanClient().search("片名"), [])

    @patch("csw.douban.requests.get")
    def test_search_non_json_returns_empty(self, get):
        get.return_value = Mock(status_code=200, json=Mock(side_effect=ValueError("bad json")))
        self.assertEqual(DoubanClient().search("片名"), [])

    @patch("csw.douban.requests.get")
    def test_detail_parses_subject(self, get):
        get.return_value = Mock(status_code=200, json=lambda: {"r": 0, "subject": {
            "title": "流浪地球", "rate": "7.9", "types": ["科幻", "冒险"],
            "duration": "125分钟", "release_year": "2019", "actors": ["演员"],
            "directors": ["导演"], "region": "中国大陆",
        }})
        self.assertEqual(DoubanClient().detail("123"), {
            "title": "流浪地球", "rate": "7.9", "types": ["科幻", "冒险"],
            "duration": "125分钟", "year": "2019", "actors": ["演员"],
            "directors": ["导演"], "region": "中国大陆",
        })

    @patch("csw.douban.requests.get", side_effect=requests.RequestException("offline"))
    def test_detail_error_returns_none(self, _get):
        self.assertIsNone(DoubanClient().detail("123"))

    def test_clean_title_removes_zero_width_and_trailing_year(self):
        self.assertEqual(clean_title("流浪地球\u200e (2019)"), "流浪地球")
        self.assertEqual(clean_title("奥本海默 Oppenheimer\u200e（2023）"), "奥本海默 Oppenheimer")
        self.assertEqual(clean_title("三体"), "三体")
        self.assertEqual(clean_title(""), "")

    @patch("csw.douban.requests.get")
    def test_detail_title_is_cleaned(self, get):
        get.return_value = Mock(status_code=200, json=lambda: {
            "r": 0, "subject": {"title": "繁花\u200e (2023)", "release_year": "2023"},
        })
        self.assertEqual(DoubanClient().detail("1")["title"], "繁花")

    def test_download_poster_saves_image_file(self):
        payload = b"\xff\xd8\xff\xe0" + b"x" * 2048
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.return_value = Mock(
                status_code=200, content=payload, headers={"Content-Type": "image/jpeg"}
            )
            path = DoubanClient().download_poster("https://img.example/p.jpg", cache_dir=tmp)
            self.assertIsNotNone(path)
            self.assertEqual(Path(path).read_bytes(), payload)
            self.assertEqual(get.call_args.kwargs["headers"]["Referer"], "https://movie.douban.com/")

    def test_download_poster_rejects_418(self):
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.return_value = Mock(status_code=418, content=b"", headers={})
            self.assertIsNone(DoubanClient().download_poster("https://img.example/p.jpg", cache_dir=tmp))

    def test_download_poster_rejects_non_image(self):
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.return_value = Mock(
                status_code=200, content=b"<html></html>" * 100, headers={"Content-Type": "text/html"}
            )
            self.assertIsNone(DoubanClient().download_poster("https://img.example/p.jpg", cache_dir=tmp))

    def test_download_poster_reuses_cache(self):
        payload = b"\xff\xd8" + b"y" * 2048
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.return_value = Mock(
                status_code=200, content=payload, headers={"Content-Type": "image/jpeg"}
            )
            first = DoubanClient().download_poster("https://img.example/p.jpg", cache_dir=tmp)
            second = DoubanClient().download_poster("https://img.example/p.jpg", cache_dir=tmp)
            self.assertEqual(first, second)
            self.assertEqual(get.call_count, 1)


class PosterVariantsTests(unittest.TestCase):
    def test_variants_prefer_large_size(self):
        url = "https://img9.doubanio.com/view/photo/s_ratio_poster/public/p1.jpg"
        result = poster_variants(url)
        self.assertEqual(
            result[0],
            "https://img1.doubanio.com/view/photo/l_ratio_poster/public/p1.jpg",
        )
        self.assertTrue(all("/l_ratio_poster/" in candidate for candidate in result[:3]))

    def test_variants_order_is_l_then_m_then_s(self):
        url = "https://img9.doubanio.com/view/photo/s_ratio_poster/public/p1.jpg"
        result = poster_variants(url)
        last_l = max(index for index, item in enumerate(result) if "/l_ratio_poster/" in item)
        first_m = min(index for index, item in enumerate(result) if "/m_ratio_poster/" in item)
        last_m = max(index for index, item in enumerate(result) if "/m_ratio_poster/" in item)
        first_s = min(index for index, item in enumerate(result) if "/s_ratio_poster/" in item)
        self.assertLess(last_l, first_m)
        self.assertLess(last_m, first_s)
        self.assertEqual(len(result), len(set(result)))

    def test_variants_passthrough_when_no_size_token(self):
        url = "https://img1.doubanio.com/view/photo/x.jpg"
        self.assertEqual(poster_variants(url), poster_candidates(url))

    def test_download_poster_requests_large_first(self):
        url = "https://img9.doubanio.com/view/photo/s_ratio_poster/public/p1.jpg"
        payload = b"\xff\xd8" + b"p" * 2048
        with tempfile.TemporaryDirectory() as tmp, patch("csw.douban.requests.get") as get:
            get.return_value = Mock(
                status_code=200, content=payload, headers={"Content-Type": "image/jpeg"}
            )
            path = DoubanClient().download_poster(url, cache_dir=tmp)
            self.assertIsNotNone(path)
            self.assertIn("/l_ratio_poster/", get.call_args_list[0].args[0])


if __name__ == "__main__":
    unittest.main()
