"""联网搜索测试。使用模拟的 Tavily CLI 响应。"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import helpers  # noqa: F401  (helpers 负责把 scripts/ 加进 sys.path)

import web_search  # noqa: E402


class TestWebSearch(unittest.TestCase):
    def test_query_goes_to_stdin_and_excerpt_is_bounded(self):
        query = "办事指南 适用年度"
        response = subprocess.CompletedProcess([], 0, json.dumps({"results": [{
            "title": "官方指南",
            "url": "https://gov.example/guide",
            "content": "官方说明" * 200,
            "score": 0.95,
        }]}), "")
        with patch.object(web_search.subprocess, "run", return_value=response) as run:
            result, = web_search.search_public(query, domains=("gov.example",), limit=2)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], [
            "tvly", "search", "-", "--json", "--max-results", "2",
            "--include-domains", "gov.example",
        ])
        self.assertEqual(run.call_args.kwargs["input"], query + "\n")
        self.assertEqual(set(result), {"title", "url", "excerpt"})
        self.assertEqual(result["title"], "官方指南")
        self.assertEqual(result["url"], "https://gov.example/guide")
        self.assertTrue(result["excerpt"].startswith("官方说明"))
        self.assertLessEqual(len(result["excerpt"]), 600)

    def test_keeps_only_allowed_domain_and_its_subdomains(self):
        urls = [
            "https://gov.example.invalid/guide",
            "https://gov.example/guide",
            "https://notgov.example/guide",
            "https://info.gov.example/guide",
        ]
        response = subprocess.CompletedProcess([], 0, json.dumps({
            "results": [{"title": "指南", "url": url, "content": "说明"} for url in urls],
        }), "")
        with patch.object(web_search.subprocess, "run", return_value=response):
            results = web_search.search_public("公开办事指南", domains=("gov.example",))
        self.assertEqual([result["url"] for result in results], [urls[1], urls[3]])

    def test_cli_accepts_repeated_domains_and_outputs_json(self):
        public_query = "公开办事指南"
        results = [{"title": "官方指南", "url": "https://gov.example/guide", "excerpt": "说明"}]

        def search(query, domains=(), limit=5):
            self.assertEqual(query, public_query)
            self.assertEqual(list(domains), ["gov.example", "city.example"])
            self.assertEqual(limit, 2)
            return results

        argv = [
            "web_search.py", public_query,
            "--domain", "gov.example", "--domain", "city.example", "--limit", "2",
        ]
        stdout = io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(stdout):
            with patch.object(web_search, "search_public", side_effect=search) as call:
                self.assertEqual(web_search.main(), 0)
        call.assert_called_once()
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["searched_at"])
        self.assertEqual(payload["results"], results)

    def test_timeout_reports_search_error_and_cli_exits_nonzero(self):
        argv = ["web_search.py", "公开办事指南"]
        stdout, stderr = io.StringIO(), io.StringIO()
        timeout = subprocess.TimeoutExpired(["tvly", "search"], 5)
        with patch.object(web_search.subprocess, "run", side_effect=timeout):
            with self.assertRaises(web_search.SearchError):
                web_search.search_public(argv[1])
            with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(web_search.main(), 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertTrue(stderr.getvalue().strip())


if __name__ == "__main__":
    unittest.main()
