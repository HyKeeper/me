#!/usr/bin/env python3
"""查找公开证据候选。搜索词由调用方明确传入，脚本不读取记忆库。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit


class SearchError(RuntimeError):
    """公开检索未完成。"""


def search_public(query: str, domains=(), limit: int = 5) -> list[dict[str, str]]:
    cmd = ["tvly", "search", "-", "--json", "--max-results", str(limit)]
    if domains:
        cmd.extend(["--include-domains", ",".join(domains)])
    try:
        completed = subprocess.run(
            cmd,
            input=query + "\n",
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
    except FileNotFoundError:
        raise SearchError("未找到 Tavily CLI（tvly），请安装后运行 tvly login。") from None
    except subprocess.TimeoutExpired:
        raise SearchError("公开检索超时，请稍后重试。") from None
    except (OSError, UnicodeError):
        raise SearchError("无法运行 Tavily CLI 或读取其输出。") from None

    if completed.returncode != 0:
        raise SearchError("请检查 Tavily CLI 的登录状态、网络和额度。")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise SearchError("Tavily 返回了无效的 JSON。") from None
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        raise SearchError("Tavily 返回结果缺少 results 列表。")

    sources = []
    for result in results:
        if not isinstance(result, dict) or not isinstance(result.get("url"), str):
            continue
        url = result["url"].strip()
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        host = (parsed.hostname or "").rstrip(".")
        if parsed.scheme not in {"https", "http"} or not host or parsed.username is not None:
            continue
        if domains and not any(host == domain or host.endswith("." + domain) for domain in domains):
            continue
        title = result.get("title")
        excerpt = result.get("content")
        sources.append({
            "url": url,
            "title": " ".join(title.split())[:200] if isinstance(title, str) else host,
            "excerpt": " ".join(excerpt.split())[:600] if isinstance(excerpt, str) else "",
        })
        if len(sources) == limit:
            break
    return sources


def parse_domain(value: str) -> str:
    domain = value.strip().lower().rstrip(".")
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain):
        raise argparse.ArgumentTypeError("域名形如 gov.cn，无需协议或路径")
    return domain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检索公开网页，返回待核验证据（需要 Tavily CLI）")
    parser.add_argument("query", help="只填写公开关键词，不传入私人问题或笔记")
    parser.add_argument("--domain", action="append", type=parse_domain, default=[], help="允许的来源域名，可多次指定")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=5, help="候选数量上限，默认 5")
    args = parser.parse_args(argv)
    query = args.query.strip()
    if not query or len(query) > 400 or len(query.splitlines()) != 1:
        parser.error("请提供 1 至 400 字符的单行公开关键词")

    try:
        results = search_public(query, args.domain, args.limit)
    except SearchError as exc:
        print(f"联网检索失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "type": "web_search_candidates",
        "query": query,
        "searched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "results": results,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
