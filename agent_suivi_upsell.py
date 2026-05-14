#!/usr/bin/env python3
"""
AGENT SUIVI POST-ACHAT + UPSELL — Alex Diome
Séquence automatique 7 jours après achat de l'ebook
+ Webhook Gumroad pour activation auto

Déploiement : Railway.app
"""

import os
import json
import logging
import asyncio
from pathlib import Path
from datetime import datetime, time as dtime
from aiohttp import web
from dashboard import compute_stats, render_dashboard
from tiktok_generator import (
    log_question,
    load_scripts,
    generate_scripts,
    render_scripts_html,
)
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ============================================================
# CONFIGURATION
# ============================================================

TOKEN = os.environ.get("TELEGRAM_TOKEN")
ADMIN_ID = os.environ.get("ADMIN_TELEGRAM_ID")
GUMROAD_LINK = os.environ.get("GUMROAD_LINK", "https://alexdiome.gumroad.com/l/importateur")
UPSELL_LINK = os.environ.get("UPSELL_LINK", "https://alexdiome.gumroad.com/l/coaching")
DAILY_HOUR = int(os.environ.get("DAILY_HOUR", "9"))
DATA_PATH = os.environ.get("DATA_PATH", "./data")
PORT = int(os.environ.get("PORT", "8080"))
GUMROAD_WEBHOOK_SECRET = os.environ.get("GUMROAD_WEBHOOK_SECRET", "")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "AlexDiomeCoachBot")
DASHBOARD_KEY = os.environ.get("DASHBOARD_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-4-5-20251001")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN manquant — configure-le dans Railway > Variables")

# ============================================================
# PERSISTENCE JSON
# ============================================================

Path(DATA_PATH).mkdir(parents=True, exist_ok=True)

def _load(filename, default):
    fp = os.path.join(DATA_PATH, filename)
    if not os.path.exists(fp):
        return default
    try:
        with open(fp, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(default, dict) and data and all(isinstance(k, str) and k.isdigit() for k in data.keys()):
            return {int(k): v for k, v in data.items()}
        return data
    except Exception as e:
        logger.error(f"Erreur lecture {filename}: {e}")
        return default

def _save(filename, data):
    fp = os.path.join(DATA_PATH, filename)
    try:
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Erreur écriture {filename}: {e}")

clients_db = _load("clients_db.json", {})
purchases = _load("purchases.json", {})  # sale_id (str) -> {email, name, price, date, claimed, telegram_user_id}

# ============================================================
# SÉQUENCE POST-ACHAT — 7 JOURS
# ============================================================

SEQUENCE = {
    1: {"titre": "Jour 1 — Bienvenue", "message": """
🎉 *Jour 1 — Tu as fait le bon choix.*

Félicitations pour ton guide !

Aujourd'hui une seule chose à faire :

👉 *Crée ton compte Alibaba gratuit*
→ alibaba.com → Sign Up

Prends 10 minutes. C'est ta porte d'entrée vers les fournisseurs chinois.

Demain je t'envoie comment trouver ton premier produit gagnant.

_Alex Diome_
"""},
    2: {"titre": "Jour 2 — Ton premier produit", "message": """
📦 *Jour 2 — Trouver ton produit gagnant*

Sur Alibaba, tape dans la recherche :
→ *"cosmetics wholesale"*
→ *"phone accessories wholesale"*

*Ce que tu cherches :*
✅ Prix unitaire moins de 2$ pour débuter
✅ Minimum Order Quantity (MOQ) 50 pièces max
✅ Fournisseur avec badge "Verified Supplier"

Note 3 produits qui t'intéressent.

Demain je t'explique comment contacter les fournisseurs.

_Alex Diome_
"""},
    3: {"titre": "Jour 3 — Contacter les fournisseurs", "message": """
📧 *Jour 3 — Envoie ton premier message fournisseur*

Prends le modèle de message du chapitre 4 de ton guide.

Envoie-le à *5 fournisseurs différents* pour le même produit.

*Règle d'or :* Ne contacte jamais un seul fournisseur. La concurrence joue pour toi.

Dans 24-48h tu auras des réponses avec les prix.

C'est là que la négociation commence.

_Alex Diome_
"""},
    4: {"titre": "Jour 4 — Calculer ta marge", "message": """
🧮 *Jour 4 — Calcule ta marge AVANT de commander*

Tu as les prix des fournisseurs ?

Utilise cette formule du guide :

*Prix de revient réel =*
Prix produit + Agent (8%) + Fret + Douane + Transitaire

*Règle absolue :*
Ne commande jamais en dessous de 3x ton prix de revient.

Si la marge n'est pas là → change de produit. Simple.

_Alex Diome_
"""},
    5: {"titre": "Jour 5 — Prépare ta vente", "message": """
📱 *Jour 5 — Prépare ton WhatsApp Business*

Avant même de commander, prépare ta vitrine :

1. Télécharge *WhatsApp Business*
2. Photo de profil professionnelle
3. Description : ce que tu vends
4. Catalogue : ajoute les photos produits du fournisseur
5. Message de bienvenue automatique

Tes premiers clients arrivent via WhatsApp. Sois prêt.

_Alex Diome_
"""},
    6: {"titre": "Jour 6 — Passe ta première commande", "message": """
🚀 *Jour 6 — Le moment de passer à l'action*

Tu as :
✅ Ton compte Alibaba
✅ Ton produit sélectionné
✅ Ta marge calculée
✅ Ton WhatsApp Business prêt

*Il reste une seule chose : commander.*

Commence petit. 20 à 50 pièces maximum pour le premier ordre.

Tu valides la qualité. Tu vends. Tu recommandes en plus grande quantité.

C'est le cycle qui construit ton business.

_Alex Diome_
"""},
    7: {"titre": "Jour 7 — Bilan et prochaine étape", "message": """
🏆 *Jour 7 — Tu es prêt.*

En 7 jours tu as :
→ Ton compte Alibaba créé
→ Ton produit identifié
→ Tes fournisseurs contactés
→ Ta marge calculée
→ Ton WhatsApp Business prêt

La majorité des gens qui achètent des guides n'agissent jamais.

*Toi tu as agi.*

---

🎯 *Prochaine étape : aller plus loin*

Beaucoup de mes clients me demandent un accompagnement personnalisé pour :
• Choisir le bon produit selon leur budget
• Négocier directement avec mes fournisseurs
• Construire leur réseau de revendeurs

Si tu veux aller plus vite avec mon aide directe, réponds *"COACHING"* ici.

_Alex Diome_
"""}
}

MSG_UPSELL = """
🎯 *Coaching Personnalisé — Alex Diome*

Tu as le guide. Maintenant passe à la vitesse supérieure.

*Ce que tu obtiens avec le coaching :*
✅ 3 sessions vidéo avec Alex (1h chacune)
✅ Sélection personnalisée de tes 3 produits gagnants
✅ Introduction directe à mes fournisseurs fiables
✅ Suivi WhatsApp pendant 30 jours
✅ Accès au groupe privé importateurs

*Pour qui :*
→ Tu veux aller plus vite
→ Tu veux éviter les erreurs coûteuses
→ Tu veux mes contacts directs en Chine

*Prix :* 150€ / 100 000 FCFA

Places limitées à 10 par mois.

👉 Réserver ma place : {}
""".format(UPSELL_LINK)

MSG_TEMOIGNAGE_REQUEST = """
⭐ *Une dernière chose...*

Tu utilises le guide depuis quelques jours maintenant.

Est-ce que tu peux me dire en 2-3 phrases comment ça se passe pour toi ?

Ton retour m'aide à améliorer le guide et aide d'autres personnes à se décider.

Merci 🙏
_Alex Diome_
"""

MSG_REFERRAL = """
👥 *Programme Partenaire Alex Diome*

Tu connais quelqu'un qui voudrait importer depuis la Chine ?

*Comment ça marche :*
→ Tu partages ton lien personnel
→ Quelqu'un achète via ton lien
→ Tu reçois *30% de commission* — soit 2 400 FCFA par vente

Pour obtenir ton lien affilié personnel, réponds *"AFFILIÉ"* ici.

_Alex Diome_
"""

MSG_NOT_VERIFIED = """
👋 Hé !

Pour activer ton suivi personnalisé, tu dois venir ici *via le lien sur ta page de téléchargement Gumroad* (juste après ton achat).

Ce lien me permet de te reconnaître automatiquement.

Si tu as déjà acheté et que tu n'as pas le lien, contacte : contact@alexdiome.com
"""

# ============================================================
# KEYBOARDS
# ============================================================

def keyboard_suivi(jour):
    buttons = [[InlineKeyboardButton("✅ C'est fait !", callback_data=f"done_{jour}")]]
    if jour >= 7:
        buttons.append([InlineKeyboardButton("🎯 En savoir plus sur le coaching", callback_data="upsell")])
    buttons.append([InlineKeyboardButton("❓ J'ai une question", callback_data="question")])
    return InlineKeyboardMarkup(buttons)

def keyboard_upsell():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 Je veux le coaching", url=UPSELL_LINK)],
        [InlineKeyboardButton("👥 Programme affilié", callback_data="referral")],
        [InlineKeyboardButton("Pas maintenant", callback_data="plus_tard")],
    ])

# ============================================================
# HANDLERS TELEGRAM
# ============================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Démarre la séquence — supporte deep link /start SALE_ID depuis Gumroad"""
    user = update.effective_user
    user_id = user.id

    # Deep link Gumroad : /start <sale_id>
    sale_id = context.args[0] if context.args else None
    verified_purchase = None

    if sale_id and sale_id in purchases:
        verified_purchase = purchases[sale_id]
        verified_purchase["claimed"] = True
        verified_purchase["telegram_user_id"] = user_id
        verified_purchase["claimed_at"] = datetime.now().isoformat()
        _save("purchases.json", purchases)
        logger.info(f"✅ Achat {sale_id} réclamé par {user.first_name} ({user_id})")

    # Pas d'achat vérifié ET client pas déjà enregistré → bloquer
    if not verified_purchase and user_id not in clients_db:
        await update.message.reply_text(MSG_NOT_VERIFIED, parse_mode="Markdown")
        if ADMIN_ID:
            try:
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=f"⚠️ Tentative /start sans achat vérifié : {user.first_name} (@{user.username}) ID:{user_id}"
                )
            except Exception:
                pass
        return

    # Enregistrement client
    clients_db[user_id] = {
        "name": user.first_name,
        "username": user.username,
        "purchase_date": datetime.now().isoformat(),
        "day_sequence": 1,
        "upsell_offered": False,
        "testimonial_requested": False,
        "sale_id": sale_id,
        "email": verified_purchase["email"] if verified_purchase else None
    }
    _save("clients_db.json", clients_db)

    msg = SEQUENCE[1]["message"]
    await update.message.reply_text(
        msg,
        parse_mode="Markdown",
        reply_markup=keyboard_suivi(1)
    )

    if ADMIN_ID:
        try:
            extra = f" · Sale {sale_id}" if sale_id else ""
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🆕 Nouveau client séquence : {user.first_name} (@{user.username}){extra}"
            )
        except Exception as e:
            logger.error(f"Notif admin échouée: {e}")

async def envoyer_jour(context: ContextTypes.DEFAULT_TYPE):
    """Job quotidien — envoie le message du jour à chaque client"""
    logger.info(f"Job quotidien — {len(clients_db)} clients à traiter")
    for user_id, data in list(clients_db.items()):
        jour = data.get("day_sequence", 1)

        if jour > 7:
            if not data.get("upsell_offered"):
                try:
                    await context.bot.send_message(
                        chat_id=user_id, text=MSG_UPSELL,
                        parse_mode="Markdown", reply_markup=keyboard_upsell()
                    )
                    clients_db[user_id]["upsell_offered"] = True
                    _save("clients_db.json", clients_db)
                except Exception as e:
                    logger.error(f"Erreur upsell {user_id}: {e}")
            continue

        try:
            msg = SEQUENCE[jour]["message"]
            await context.bot.send_message(
                chat_id=user_id, text=msg,
                parse_mode="Markdown", reply_markup=keyboard_suivi(jour)
            )
            clients_db[user_id]["day_sequence"] += 1
            _save("clients_db.json", clients_db)

            if jour == 5 and not data.get("testimonial_requested"):
                await asyncio.sleep(3)
                await context.bot.send_message(chat_id=user_id, text=MSG_TEMOIGNAGE_REQUEST, parse_mode="Markdown")
                clients_db[user_id]["testimonial_requested"] = True
                _save("clients_db.json", clients_db)

            if jour == 7:
                await asyncio.sleep(5)
                await context.bot.send_message(chat_id=user_id, text=MSG_REFERRAL, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Erreur envoi jour {jour} à {user_id}: {e}")

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = update.effective_user.id

    if data.startswith("done_"):
        await query.message.reply_text(
            "💪 Excellent ! Tu avances bien.\n\nLe message de demain arrive dans 24h.",
            parse_mode="Markdown"
        )
    elif data == "upsell":
        await query.message.reply_text(MSG_UPSELL, parse_mode="Markdown", reply_markup=keyboard_upsell())
        if user_id in clients_db:
            clients_db[user_id]["upsell_offered"] = True
            _save("clients_db.json", clients_db)
    elif data == "referral":
        await query.message.reply_text(MSG_REFERRAL, parse_mode="Markdown")
    elif data == "question":
        await query.message.reply_text(
            "Pose ta question ici, Alex te répond personnellement 👇",
            parse_mode="Markdown"
        )
    elif data == "plus_tard":
        await query.message.reply_text(
            "Pas de souci ! Je suis là quand tu es prêt. 🤝",
            parse_mode="Markdown"
        )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text.lower()

    if "coaching" in text:
        await update.message.reply_text(MSG_UPSELL, parse_mode="Markdown", reply_markup=keyboard_upsell())
    elif "affili" in text:
        await update.message.reply_text(
            "Pour obtenir ton lien affilié personnel, envoie ton email à contact@alexdiome.com\n\n"
            "Tu recevras ton lien et les instructions dans les 24h. 👍",
            parse_mode="Markdown"
        )
    else:
        # Logger la question pour génération de scripts TikTok ultérieure
        client_name = clients_db.get(user_id, {}).get("name", update.effective_user.first_name)
        try:
            log_question(DATA_PATH, user_id, client_name, update.message.text)
        except Exception as e:
            logger.error(f"Erreur log_question: {e}")

        if ADMIN_ID:
            try:
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=f"💬 Message de {client_name} (ID: {user_id}) :\n\n{update.message.text}\n\n"
                         f"Réponds via /reply {user_id} [ton message]"
                )
            except Exception:
                pass
        await update.message.reply_text(
            "Message reçu ! Alex te répond dans les plus brefs délais. ⚡",
            parse_mode="Markdown"
        )

# ============================================================
# COMMANDES ADMIN
# ============================================================

async def reply_client(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_user.id) != str(ADMIN_ID):
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /reply USER_ID Message")
        return
    target_id = context.args[0]
    message = " ".join(context.args[1:])
    try:
        await context.bot.send_message(
            chat_id=int(target_id),
            text=f"💬 *Alex Diome :*\n\n{message}",
            parse_mode="Markdown"
        )
        await update.message.reply_text("✅ Message envoyé.")
    except Exception as e:
        await update.message.reply_text(f"❌ Erreur : {e}")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_user.id) != str(ADMIN_ID):
        return
    total = len(clients_db)
    upsell_offered = sum(1 for c in clients_db.values() if c.get("upsell_offered"))
    completed = sum(1 for c in clients_db.values() if c.get("day_sequence", 1) > 7)
    total_sales = len(purchases)
    claimed = sum(1 for p in purchases.values() if p.get("claimed"))
    activation_rate = (claimed / total_sales * 100) if total_sales else 0
    msg = (
        f"📊 *Stats Bot Suivi*\n\n"
        f"💰 Ventes Gumroad : {total_sales}\n"
        f"✅ Activations Telegram : {claimed} ({activation_rate:.1f}%)\n\n"
        f"👥 Clients en séquence : {total}\n"
        f"🏁 Séquence terminée : {completed}\n"
        f"🎯 Upsell proposé : {upsell_offered}\n"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")

async def run_now(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_user.id) != str(ADMIN_ID):
        return
    await update.message.reply_text("🚀 Lancement manuel de la séquence quotidienne...")
    await envoyer_jour(context)
    await update.message.reply_text("✅ Séquence envoyée.")

async def scripts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Génère 5 nouveaux scripts TikTok via Claude — /scripts (admin only)"""
    if str(update.effective_user.id) != str(ADMIN_ID):
        return
    if not ANTHROPIC_API_KEY:
        await update.message.reply_text("❌ ANTHROPIC_API_KEY non configurée dans Railway.")
        return
    await update.message.reply_text("🎬 Génération en cours via Claude... ~10s")
    result = await generate_scripts(
        data_path=DATA_PATH,
        api_key=ANTHROPIC_API_KEY,
        model=CLAUDE_MODEL
    )
    if "error" in result:
        await update.message.reply_text(f"❌ {result['error']}")
        return
    scripts = result.get("scripts", [])
    summary = f"✅ {len(scripts)} scripts générés depuis {result['question_count']} questions clients.\n\n"
    for i, s in enumerate(scripts, 1):
        summary += f"*#{i} — {s.get('titre','')}*\n"
        summary += f"_{s.get('objection_visee','')}_\n"
        summary += f"Hook : « {s.get('hook','')} »\n\n"
    summary += f"📺 Détails complets : ouvre le dashboard puis bouton TikTok"
    # Telegram limite à 4096 chars
    await update.message.reply_text(summary[:4000], parse_mode="Markdown")

async def unclaimed(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Liste les achats Gumroad non activés sur Telegram"""
    if str(update.effective_user.id) != str(ADMIN_ID):
        return
    pending = [(sid, p) for sid, p in purchases.items() if not p.get("claimed")]
    if not pending:
        await update.message.reply_text("✅ Tous les achats sont activés.")
        return
    lines = [f"⏳ *{len(pending)} achats non activés :*\n"]
    for sid, p in pending[:20]:
        lines.append(f"• {p.get('name', '?')} — {p.get('email', '?')}\n  Lien : https://t.me/{BOT_USERNAME}?start={sid}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown", disable_web_page_preview=True)

# ============================================================
# WEBHOOK GUMROAD (serveur HTTP en parallèle du polling)
# ============================================================

async def webhook_gumroad(request: web.Request):
    """Reçoit le ping Gumroad après chaque vente"""
    try:
        # Auth optionnelle via query param ?secret=...
        if GUMROAD_WEBHOOK_SECRET:
            if request.query.get("secret") != GUMROAD_WEBHOOK_SECRET:
                logger.warning(f"Webhook secret invalide depuis {request.remote}")
                return web.Response(status=401, text="unauthorized")

        data = await request.post()
        sale_id = data.get("sale_id") or data.get("order_number") or ""
        email = data.get("email", "")
        name = data.get("full_name", "") or data.get("purchaser_id", "")
        price = data.get("price", "0")
        product = data.get("product_name", "")

        if not sale_id:
            return web.Response(status=400, text="missing sale_id")

        purchases[sale_id] = {
            "email": email,
            "name": name,
            "price": price,
            "product": product,
            "date": datetime.now().isoformat(),
            "claimed": False,
            "telegram_user_id": None
        }
        _save("purchases.json", purchases)

        logger.info(f"📦 Vente Gumroad enregistrée : {email} — {price} — sale_id {sale_id}")

        # Notification admin avec lien d'activation manuel au cas où
        bot = request.app["bot"]
        if ADMIN_ID and bot:
            try:
                activate_link = f"https://t.me/{BOT_USERNAME}?start={sale_id}"
                await bot.send_message(
                    chat_id=ADMIN_ID,
                    text=(f"💰 *VENTE GUMROAD*\n\n"
                          f"👤 {name}\n"
                          f"📧 {email}\n"
                          f"💵 {price}\n"
                          f"📦 {product}\n"
                          f"🆔 `{sale_id}`\n\n"
                          f"Lien activation : {activate_link}"),
                    parse_mode="Markdown",
                    disable_web_page_preview=True
                )
            except Exception as e:
                logger.error(f"Notif vente échouée: {e}")

        return web.Response(status=200, text="ok")
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return web.Response(status=500, text="error")

async def health(request: web.Request):
    return web.json_response({
        "status": "up",
        "purchases": len(purchases),
        "clients": len(clients_db),
    })

async def dashboard_view(request: web.Request):
    """Dashboard HTML protégé par ?key=DASHBOARD_KEY"""
    if not DASHBOARD_KEY:
        return web.Response(
            status=503,
            text="Dashboard désactivé — configure DASHBOARD_KEY dans Railway.",
            content_type="text/plain"
        )
    if request.query.get("key") != DASHBOARD_KEY:
        return web.Response(status=401, text="unauthorized", content_type="text/plain")
    stats = compute_stats(clients_db, purchases)
    html = render_dashboard(stats, BOT_USERNAME, DASHBOARD_KEY)
    return web.Response(text=html, content_type="text/html", charset="utf-8")

async def stats_api(request: web.Request):
    """Endpoint JSON pour intégration externe (Notion, Zapier...)"""
    if not DASHBOARD_KEY or request.query.get("key") != DASHBOARD_KEY:
        return web.Response(status=401, text="unauthorized")
    stats = compute_stats(clients_db, purchases)
    api_stats = {k: v for k, v in stats.items() if k not in ("recent_sales", "unclaimed_list")}
    return web.json_response(api_stats)

async def tiktok_view(request: web.Request):
    """Affiche les scripts TikTok générés"""
    if not DASHBOARD_KEY or request.query.get("key") != DASHBOARD_KEY:
        return web.Response(status=401, text="unauthorized", content_type="text/plain")
    scripts_data = load_scripts(DATA_PATH)
    regen_url = f"/tiktok/generate?key={DASHBOARD_KEY}"
    html = render_scripts_html(scripts_data, regen_url)
    return web.Response(text=html, content_type="text/html", charset="utf-8")

async def tiktok_generate(request: web.Request):
    """Déclenche la génération de nouveaux scripts via Claude API"""
    if not DASHBOARD_KEY or request.query.get("key") != DASHBOARD_KEY:
        return web.Response(status=401, text="unauthorized", content_type="text/plain")
    if not ANTHROPIC_API_KEY:
        return web.Response(
            status=503,
            text="ANTHROPIC_API_KEY non configurée dans Railway.",
            content_type="text/plain"
        )
    logger.info("🎬 Génération scripts TikTok demandée...")
    result = await generate_scripts(
        data_path=DATA_PATH,
        api_key=ANTHROPIC_API_KEY,
        model=CLAUDE_MODEL
    )
    if "error" in result:
        return web.Response(
            status=400,
            text=f"❌ {result['error']}\n\n← Retour : /tiktok?key={DASHBOARD_KEY}",
            content_type="text/plain"
        )
    # Notif admin
    bot = request.app["bot"]
    if ADMIN_ID and bot:
        try:
            await bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🎬 *{len(result['scripts'])} scripts TikTok générés*\n\n"
                     f"Basés sur {result['question_count']} questions clients.\n"
                     f"Voir : /dashboard puis bouton TikTok",
                parse_mode="Markdown"
            )
        except Exception:
            pass
    # Redirige vers la page d'affichage
    raise web.HTTPFound(f"/tiktok?key={DASHBOARD_KEY}")

async def post_init(application: Application):
    """Hook après init du bot — lance le serveur webhook en parallèle"""
    web_app = web.Application()
    web_app["bot"] = application.bot
    web_app.router.add_post("/webhook/gumroad", webhook_gumroad)
    web_app.router.add_get("/health", health)
    web_app.router.add_get("/", health)
    web_app.router.add_get("/dashboard", dashboard_view)
    web_app.router.add_get("/api/stats.json", stats_api)
    web_app.router.add_get("/tiktok", tiktok_view)
    web_app.router.add_post("/tiktok/generate", tiktok_generate)
    web_app.router.add_get("/tiktok/generate", tiktok_generate)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    application.bot_data["web_runner"] = runner
    logger.info(f"🌐 Webhook server actif sur :{PORT} (POST /webhook/gumroad)")

async def post_shutdown(application: Application):
    runner = application.bot_data.get("web_runner")
    if runner:
        await runner.cleanup()

# ============================================================
# MAIN
# ============================================================

def main():
    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    app.job_queue.run_daily(envoyer_jour, time=dtime(hour=DAILY_HOUR, minute=0))

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("reply", reply_client))
    app.add_handler(CommandHandler("runnow", run_now))
    app.add_handler(CommandHandler("unclaimed", unclaimed))
    app.add_handler(CommandHandler("scripts", scripts_cmd))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info(f"Agent Suivi démarré · envoi quotidien {DAILY_HOUR}h UTC · webhook :{PORT}")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
