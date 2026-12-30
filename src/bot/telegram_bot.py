"""Bot Telegram relié à l'API. Il n'accède ni aux documents, ni au serveur MCP, ni aux droits.

    python -m src.bot.telegram_bot
"""
import logging
import os
import re

import httpx
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.request import HTTPXRequest

from src.config import LLM_TIMEOUT

LOGGER = logging.getLogger("maintidoc.bot")
MAX_MESSAGE = 4000
MAX_PHOTO = 10 * 1024 * 1024
HELP = """Commandes :
/ask QUESTION : question documentaire
/analyze : envoyez une photo avec votre question en légende
/history [ÉQUIPEMENT] : historique d’un équipement
/tickets [ÉQUIPEMENT] : tickets ouverts
/create_ticket TITRE | SIGNALEMENT : préparer un ticket
/approve : approuver le brouillon affiché
/cancel : annuler le brouillon

Aide documentaire uniquement. En cas de doute, faites intervenir un technicien habilité."""
COMMANDS = [("ask", "Question documentaire"), ("analyze", "Analyse d’une photographie"),
            ("history", "Historique d’un équipement"), ("tickets", "Tickets ouverts"),
            ("create_ticket", "Préparer un ticket"), ("approve", "Approuver le brouillon affiché"),
            ("cancel", "Annuler l’action en attente"), ("help", "Aide")]
KINDS = {"text": "texte", "table": "tableau", "image": "figure"}


class ApiError(Exception):
    """Message de l'API destiné à l'utilisateur."""


class ApiClient:
    def __init__(self, url, service_key, transport=None):
        self.http = httpx.AsyncClient(base_url=url, transport=transport,
                                      headers={"Authorization": f"Bearer {service_key}"},
                                      timeout=httpx.Timeout(2 * LLM_TIMEOUT + 60, connect=10))

    async def request(self, telegram_id, method, path, **options):
        try:
            response = await self.http.request(
                method, path, headers={"X-External-User": f"telegram:{telegram_id}"}, **options)
        except httpx.TimeoutException:
            raise ApiError("Le délai de réponse est dépassé. Réessayez plus tard.") from None
        except httpx.HTTPError:
            raise ApiError("Le service MAINTiDOC est indisponible.") from None
        if response.is_success:
            return response.content if response.headers.get("content-type") == "image/png" else response.json()
        detail = None
        if response.headers.get("content-type", "").startswith("application/json"):
            detail = response.json().get("detail")
        raise ApiError(detail if isinstance(detail, str) else "Demande invalide ou trop longue.")


async def say(update, text, keyboard=None):
    """Texte brut, sans mise en forme : le contenu des documents n'est pas interprété par Telegram."""
    parts = [text[i:i + MAX_MESSAGE] for i in range(0, len(text), MAX_MESSAGE)]
    for number, part in enumerate(parts, start=1):
        await update.effective_message.reply_text(
            part, reply_markup=keyboard if number == len(parts) else None, disable_web_page_preview=True)


def guarded(handler):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            await handler(update, context)
        except ApiError as exc:
            await say(update, str(exc))
    return wrapper


def call(update, context, method, path, **options):
    api: ApiClient = context.bot_data["api"]
    return api.request(update.effective_user.id, method, path, **options)


def format_reply(reply):
    parts = []
    if reply["observation"]:
        parts.append("Observation de la photo (non vérifiée) :\n" + reply["observation"])
    parts.append(reply["answer"] or reply["clarification_question"])
    if reply["uncertainties"]:
        parts.append("Incertitudes :\n" + "\n".join(f"- {item}" for item in reply["uncertainties"]))
    if reply["citations"]:
        parts.append("Sources :\n" + "\n".join(
            f"- {c['source']}, p.{c['page']} ({KINDS[c['kind']]})" for c in reply["citations"]))
        parts.append("En cas de doute, faites intervenir un technicien habilité.")
    return "\n\n".join(parts)


def page_buttons(reply):
    pages = dict.fromkeys((c["source"], c["page"]) for c in reply["citations"])
    buttons = [InlineKeyboardButton(f"Voir p.{page}", callback_data=data) for source, page in pages
               if len((data := f"page:{page}:{source}").encode()) <= 64]
    return InlineKeyboardMarkup([buttons]) if buttons else None


async def answer(update, context, path, **options):
    await update.effective_chat.send_action(ChatAction.TYPING)
    await say(update, "Recherche en cours. Sans GPU, la réponse peut prendre plusieurs minutes.")
    reply = await call(update, context, "POST", path, **options)
    await say(update, format_reply(reply), page_buttons(reply))


@guarded
async def start(update, context):
    if context.args:
        linked = await call(update, context, "POST", "/v1/link", json={"code": context.args[0]})
        await say(update, f"Compte associé à {linked['user']}.")
    profile = await call(update, context, "GET", "/v1/me")
    titles = "\n".join(f"- {document['title']}" for document in profile["documents"]) or "- aucun"
    await say(update, f"Session de {profile['user']}, équipement {profile['equipment_id']}.\n"
                      f"Documents accessibles :\n{titles}\n\n{HELP}")


@guarded
async def help_command(update, context):
    await say(update, HELP)


@guarded
async def ask(update, context):
    question = " ".join(context.args)
    if not question:
        raise ApiError("Exemple : /ask Comment vidanger l’huile du compresseur ?")
    await answer(update, context, "/v1/ask", json={"question": question})


@guarded
async def plain_text(update, context):
    await answer(update, context, "/v1/ask", json={"question": update.effective_message.text})


async def send_photo(update, context, message, question):
    attachment = message.photo[-1] if message.photo else message.document
    if (attachment.file_size or 0) > MAX_PHOTO:
        raise ApiError("Choisissez une photo de 10 Mo maximum.")
    question = question.strip()
    if not question:
        raise ApiError("Ajoutez votre question en légende de la photo.")
    content = bytes(await (await attachment.get_file()).download_as_bytearray())
    await answer(update, context, "/v1/analyze", files={"photo": ("photo", content)}, data={"question": question})


@guarded
async def photo(update, context):
    message = update.effective_message
    caption = message.caption or ""
    if caption.startswith("/analyze"):
        caption = caption.partition(" ")[2]
    await send_photo(update, context, message, caption)


@guarded
async def analyze(update, context):
    replied = update.effective_message.reply_to_message
    if not replied or not replied.photo:
        raise ApiError("Envoyez une photo avec votre question en légende, "
                       "ou répondez à une photo avec /analyze QUESTION.")
    await send_photo(update, context, replied, " ".join(context.args))


async def equipment(update, context):
    if context.args:
        return context.args[0].upper()
    return (await call(update, context, "GET", "/v1/me"))["equipment_id"]


def equipment_path(identifier, resource):
    # Un identifiant saisi ne doit pas pouvoir modifier le chemin appelé.
    if not re.fullmatch(r"[A-Z0-9-]{1,80}", identifier):
        raise ApiError("Identifiant d’équipement invalide. Exemple : PACIFIC-01.")
    return f"/v1/equipment/{identifier}/{resource}"


@guarded
async def history(update, context):
    identifier = await equipment(update, context)
    data = await call(update, context, "GET", equipment_path(identifier, "history"))
    rows = [f"- {row['date']} · {row['id']}\n{row['summary']}" for row in data["interventions"]]
    await say(update, f"Historique simulé de {identifier} :\n" + ("\n".join(rows) or "Aucune intervention."))


@guarded
async def tickets(update, context):
    identifier = await equipment(update, context)
    data = await call(update, context, "GET", equipment_path(identifier, "tickets"))
    rows = [f"- {row['id']} : {row['title']}" for row in data["tickets"]]
    await say(update, f"Tickets ouverts de {identifier} :\n" + ("\n".join(rows) or "Aucun ticket ouvert."))


@guarded
async def create_ticket(update, context):
    title, separator, description = (update.effective_message.text.partition(" ")[2]).partition("|")
    if not separator or not title.strip() or not description.strip():
        raise ApiError("Exemple : /create_ticket Contrôle du panneau | Un voyant orange est visible.")
    # L'ancien brouillon est oublié avant la demande : /approve ne vise que le contenu affiché.
    context.user_data.pop("draft", None)
    identifier = (await call(update, context, "GET", "/v1/me"))["equipment_id"]
    data = await call(update, context, "POST", "/v1/drafts", json={
        "equipment_id": identifier, "title": title.strip(), "description": description.strip()})
    draft = data["draft"]
    warning = f"\n\nAttention : {data['open_tickets']} ticket(s) déjà ouvert(s)." if data["open_tickets"] else ""
    await say(update, f"BROUILLON, aucun ticket n’est créé.\nÉquipement : {draft['equipment_id']}\n"
                      f"Titre : {draft['title']}\n\n{draft['description']}")
    key = data["draft_id"]
    await say(update, "Relisez le contenu exact ci-dessus, puis approuvez ou annulez." + warning,
              InlineKeyboardMarkup([[InlineKeyboardButton("Approuver et créer", callback_data=f"approve:{key}"),
                                     InlineKeyboardButton("Annuler", callback_data=f"cancel:{key}")]]))
    # Enregistré seulement après l'affichage complet du brouillon.
    context.user_data["draft"] = (key, data["content_hash"])


async def decide(update, context, action, identifier=None):
    pending = context.user_data.get("draft")
    if not pending or (identifier and pending[0] != identifier):
        raise ApiError("Aucun brouillon en attente, ou brouillon remplacé. Utilisez /create_ticket.")
    body = {"json": {"content_hash": pending[1]}} if action == "approve" else {"json": {}}
    result = await call(update, context, "POST", f"/v1/drafts/{pending[0]}/{action}", **body)
    context.user_data.pop("draft", None)
    if result["status"] == "created":
        await say(update, f"Ticket simulé créé : {result['ticket']['id']}")
    else:
        await say(update, "Brouillon annulé. Aucun ticket n’a été créé.")


@guarded
async def approve(update, context):
    await decide(update, context, "approve")


@guarded
async def cancel(update, context):
    await decide(update, context, "cancel")


@guarded
async def button(update, context):
    query = update.callback_query
    await query.answer()
    action, _, value = query.data.partition(":")
    if action in {"approve", "cancel"}:
        await decide(update, context, action, value)
    elif action == "page":
        page, _, source = value.partition(":")
        content = await call(update, context, "GET", f"/v1/documents/{source}/pages/{page}")
        await update.effective_message.reply_photo(content, caption=f"{source}, p.{page}")


async def on_error(update, context):
    LOGGER.error("Erreur du bot : %s", type(context.error).__name__)
    if isinstance(update, Update) and update.effective_message:
        await say(update, "La demande n’a pas abouti. Réessayez.")


async def publish_commands(application):
    await application.bot.set_my_commands([BotCommand(*command) for command in COMMANDS])


async def close_api(application):
    await application.bot_data["api"].http.aclose()


def build(builder, api):
    application = builder.post_init(publish_commands).post_shutdown(close_api).build()
    application.bot_data["api"] = api
    private = filters.ChatType.PRIVATE  # les réponses et brouillons ne doivent pas s'afficher dans un groupe
    for name, handler in [("start", start), ("help", help_command), ("ask", ask), ("analyze", analyze),
                          ("history", history), ("tickets", tickets), ("create_ticket", create_ticket),
                          ("approve", approve), ("cancel", cancel)]:
        # Une recherche longue ne doit pas bloquer les autres utilisateurs.
        application.add_handler(CommandHandler(name, handler, private, block=name not in {"ask", "analyze"}))
    images = filters.PHOTO | filters.Document.MimeType("image/jpeg") | filters.Document.MimeType("image/png")
    application.add_handler(MessageHandler(private & images, photo, block=False))
    application.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, plain_text, block=False))
    application.add_handler(CallbackQueryHandler(button))
    application.add_error_handler(on_error)
    return application


def telegram_request():
    """Force IPv4 : sur certains réseaux, l'IPv6 de Telegram est annoncé mais injoignable."""
    transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=2)
    return HTTPXRequest(connect_timeout=15, read_timeout=20, write_timeout=30, httpx_kwargs={"transport": transport})


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    # httpx journalise les URL de Telegram, qui contiennent le jeton du bot.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    key = os.environ.get("MAINTIDOC_SERVICE_KEY")
    if not token or not key:
        raise SystemExit("Définissez TELEGRAM_BOT_TOKEN et MAINTIDOC_SERVICE_KEY dans .env (voir .env.example).")
    api = ApiClient(os.environ.get("MAINTIDOC_API_URL", "http://127.0.0.1:8000"), key)
    builder = Application.builder().token(token).request(telegram_request()).get_updates_request(telegram_request())
    build(builder, api).run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
