import unittest
from unittest.mock import Mock, patch

import requests

from csw.douban import DoubanClient


class DoubanClientTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
