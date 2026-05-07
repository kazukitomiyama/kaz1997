"""Notion API ラッパー。

公式 SDK (notion-client) を薄くラップし、
プロパティ取得 / 書き込みのユーティリティとページネーション対応 query_all を提供する。
"""

from __future__ import annotations

import os
from typing import Any, Iterable, Optional

from notion_client import Client


class NotionWrapper:
    def __init__(self, token: Optional[str] = None):
        self._token = token or os.getenv("NOTION_INTEGRATION_SECRET", "")
        if not self._token:
            raise RuntimeError("NOTION_INTEGRATION_SECRET が未設定です")
        self.api = Client(auth=self._token)

    # --- query / read ---
    def query_all(self, database_id: str, filter_: Optional[dict] = None,
                  sorts: Optional[list[dict]] = None) -> list[dict]:
        results: list[dict] = []
        cursor: Optional[str] = None
        while True:
            kwargs: dict[str, Any] = {"database_id": database_id, "page_size": 100}
            if filter_ is not None:
                kwargs["filter"] = filter_
            if sorts is not None:
                kwargs["sorts"] = sorts
            if cursor:
                kwargs["start_cursor"] = cursor
            resp = self.api.databases.query(**kwargs)
            results.extend(resp.get("results", []))
            if not resp.get("has_more"):
                break
            cursor = resp.get("next_cursor")
        return results

    def get_page(self, page_id: str) -> dict:
        return self.api.pages.retrieve(page_id=page_id)

    def retrieve_database(self, database_id: str) -> dict:
        return self.api.databases.retrieve(database_id=database_id)

    # --- property accessors ---
    @staticmethod
    def get_title(page: dict, prop_name: str) -> str:
        prop = page.get("properties", {}).get(prop_name, {})
        return "".join(t.get("plain_text", "") for t in prop.get("title", []))

    @staticmethod
    def get_rich_text(page: dict, prop_name: str) -> str:
        prop = page.get("properties", {}).get(prop_name, {})
        return "".join(t.get("plain_text", "") for t in prop.get("rich_text", []))

    @staticmethod
    def get_select(page: dict, prop_name: str) -> Optional[str]:
        prop = page.get("properties", {}).get(prop_name, {})
        sel = prop.get("select")
        return sel.get("name") if sel else None

    @staticmethod
    def get_number(page: dict, prop_name: str) -> Optional[float]:
        prop = page.get("properties", {}).get(prop_name, {})
        return prop.get("number")

    @staticmethod
    def get_date(page: dict, prop_name: str) -> Optional[str]:
        prop = page.get("properties", {}).get(prop_name, {})
        d = prop.get("date")
        return d.get("start") if d else None

    @staticmethod
    def get_checkbox(page: dict, prop_name: str) -> bool:
        prop = page.get("properties", {}).get(prop_name, {})
        return bool(prop.get("checkbox", False))

    @staticmethod
    def get_relation_ids(page: dict, prop_name: str) -> list[str]:
        prop = page.get("properties", {}).get(prop_name, {})
        return [r.get("id", "") for r in prop.get("relation", [])]

    # --- property builders ---
    @staticmethod
    def title(text: str) -> dict:
        return {"title": [{"type": "text", "text": {"content": text or ""}}]}

    @staticmethod
    def rich_text(text: str) -> dict:
        return {"rich_text": [{"type": "text", "text": {"content": text or ""}}]}

    @staticmethod
    def number(value: Optional[float]) -> dict:
        return {"number": value}

    @staticmethod
    def select(name: Optional[str]) -> dict:
        return {"select": {"name": name} if name else None}

    @staticmethod
    def status(name: Optional[str]) -> dict:
        return {"status": {"name": name} if name else None}

    @staticmethod
    def date(start: Optional[str], end: Optional[str] = None) -> dict:
        if not start:
            return {"date": None}
        d = {"start": start}
        if end:
            d["end"] = end
        return {"date": d}

    @staticmethod
    def checkbox(value: bool) -> dict:
        return {"checkbox": bool(value)}

    @staticmethod
    def relation(page_ids: Iterable[str]) -> dict:
        return {"relation": [{"id": pid} for pid in page_ids if pid]}

    @staticmethod
    def url(value: Optional[str]) -> dict:
        return {"url": value}

    @staticmethod
    def email(value: Optional[str]) -> dict:
        return {"email": value}

    @staticmethod
    def phone(value: Optional[str]) -> dict:
        return {"phone_number": value}

    # --- pages ---
    def create_page(self, database_id: str, properties: dict) -> dict:
        return self.api.pages.create(parent={"database_id": database_id}, properties=properties)

    def update_page(self, page_id: str, properties: dict) -> dict:
        return self.api.pages.update(page_id=page_id, properties=properties)

    # --- databases ---
    def create_database(self, parent_page_id: str, title: str, properties: dict,
                        is_inline: bool = True) -> dict:
        return self.api.databases.create(
            parent={"type": "page_id", "page_id": parent_page_id},
            title=[{"type": "text", "text": {"content": title}}],
            properties=properties,
            is_inline=is_inline,
        )

    # --- system_settings KV helper ---
    def upsert_kv(self, db_id: str, key: str, value: str) -> None:
        existing = self.query_all(
            db_id,
            filter_={"property": "Key", "title": {"equals": key}},
        )
        if existing:
            self.update_page(existing[0]["id"], {
                "Value": self.rich_text(value),
            })
        else:
            self.create_page(db_id, {
                "Key": self.title(key),
                "Value": self.rich_text(value),
            })

    def lookup_kv(self, db_id: str, key: str) -> Optional[str]:
        existing = self.query_all(
            db_id,
            filter_={"property": "Key", "title": {"equals": key}},
        )
        if not existing:
            return None
        return self.get_rich_text(existing[0], "Value")
