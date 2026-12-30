"""Parcours Telegram complet : mises à jour simulées, puis bot, API et serveur MCP réels."""
import asyncio
from io import BytesIO
import json
import logging
from unittest.mock import patch
import unittest

import httpx
from PIL import Image
from telegram import Update
from telegram.ext import Application
from telegram.request import BaseRequest

from src.agent import photo as photo_module
from src.bot.telegram_bot import ApiClient, build
from tests.test_stage4_api import KEY, ApiCase


class FakeTelegram(BaseRequest):
    """Remplace le réseau Telegram et enregistre les messages sortants."""

    def __init__(self):
        self.sent = []
        self.photo = b""

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 5

    async def do_request(self, url, method, request_data=None, **_):
        if "/file/" in url:
            return 200, self.photo
        name = url.rsplit("/", 1)[-1]
        values = request_data.parameters if request_data else {}
        result = True
        if name == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "maintidoc_bot"}
        elif name == "getFile":
            result = {"file_id": "f", "file_unique_id": "u", "file_path": "https://api.telegram.org/file/p.jpg"}
        elif name in {"sendMessage", "sendPhoto"}:
            self.sent.append((name, values))
            result = {"message_id": len(self.sent), "date": 0, "chat": {"id": values["chat_id"], "type": "private"}}
        return 200, json.dumps({"ok": True, "result": result}).encode()


class BotTests(ApiCase, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.telegram = FakeTelegram()
        api = ApiClient("http://api", KEY, transport=httpx.ASGITransport(self.app))
        builder = Application.builder().token("1:TEST").request(self.telegram).get_updates_request(FakeTelegram())
        self.bot = build(builder, api)
        await self.bot.initialize()
        self.addAsyncCleanup(self.bot.shutdown)
        self.addAsyncCleanup(api.http.aclose)
        self.number = 0

    async def send(self, user=7, chat="private", **message):
        """Transmet un message et renvoie les textes produits en réponse."""
        before = len(self.telegram.sent)
        self.number += 1
        text = message.get("text", "")
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        sender = {"id": user, "is_bot": False, "first_name": "T"}
        body = {"message_id": self.number, "date": 0, "chat": {"id": user, "type": chat}, "from": sender}
        if "button" in message:
            update = {"callback_query": {"id": "1", "from": sender, "chat_instance": "1",
                                         "data": message["button"], "message": body}}
        else:
            update = {"message": body | message}
        await self.bot.process_update(Update.de_json({"update_id": self.number, **update}, self.bot.bot))
        pending = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()
                   and "process_update" in repr(task) or "CommandHandler" in repr(task) or "MessageHandler" in repr(task)]
        if pending:
            await asyncio.wait(pending, timeout=60)
        return [values.get("text", values.get("caption", "")) for _, values in self.telegram.sent[before:]]

    async def test_full_technician_journey(self):
        logging.getLogger("httpx").setLevel(logging.WARNING)
        code = self.identities.issue_code("technicien-demo")
        self.assertIn("technicien-demo", (await self.send(text=f"/start {code}"))[0])

        image = BytesIO()
        Image.linear_gradient("L").save(image, format="PNG")
        self.telegram.photo = image.getvalue()
        observation = photo_module.PhotoObservation(description="Panneau de commande.", uncertainties=[], clarification=None)
        with patch.object(photo_module, "analyze_photo", return_value=observation) as analyzed:
            replies = await self.send(photo=[{"file_id": "f", "file_unique_id": "u", "width": 256, "height": 256}],
                                      caption="/analyze Quand vidanger ?")
        self.assertEqual(analyzed.call_args.args, ("Quand vidanger ?", self.telegram.photo))
        self.assertIn("p.16", replies[-1])
        self.assertEqual((await self.send(button="page:16:pacific_compresseur_plongee")),
                         ["pacific_compresseur_plongee, p.16"])

        self.assertIn("DEMO-INT-001", (await self.send(text="/history"))[0])
        draft = await self.send(text="/create_ticket Contrôle | Voyant orange visible.")
        self.assertIn("Voyant orange visible.", draft[0])
        self.assertIn("p.16", draft[0])
        self.assertEqual(self.store.get_tickets("technicien-demo", "PACIFIC-01"), [])
        self.assertIn("DEMO-TKT-", (await self.send(text="/approve"))[0])
        self.assertIn("DEMO-TKT-", (await self.send(text="/tickets"))[0])
        self.assertIn("Aucun brouillon", (await self.send(text="/approve"))[0])
        self.assertEqual(len(self.store.get_tickets("technicien-demo", "PACIFIC-01")), 1)

    async def test_unauthorized_actions_are_blocked(self):
        self.assertIn("non associé", (await self.send(text="/history"))[0])
        self.link("telegram:7", "lecteur-demo")
        self.assertIn("refusé", (await self.send(text="/create_ticket A | B"))[0])
        self.assertIn("refusé", (await self.send(text="/history PACIFIC-02"))[0])
        self.assertIn("invalide", (await self.send(text="/history ../../me"))[0])
        self.assertEqual(await self.send(text="/history", chat="group"), [])

    async def test_cancel_old_button_and_text_question(self):
        self.link("telegram:7", "technicien-demo")
        self.assertIn("p.16", (await self.send(text="Quand vidanger ?"))[-1])
        await self.send(text="/create_ticket A | B")
        self.assertIn("remplacé", (await self.send(button="approve:0000"))[0])
        self.assertIn("annulé", (await self.send(text="/cancel"))[0])
        self.assertEqual(self.store.get_tickets("technicien-demo", "PACIFIC-01"), [])


if __name__ == "__main__":
    unittest.main()
