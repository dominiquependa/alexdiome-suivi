#!/usr/bin/env python3
"""
Générateur de scripts TikTok via Claude API
À partir des vraies questions clients reçues sur Telegram.
"""

import os
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

try:
    from anthropic import AsyncAnthropic
except ImportError:
    AsyncAnthropic = None

logger = logging.getLogger(__name__)


def log_question(data_path: str, user_id: int, name: str, text: str):
    """Enregistre une question client dans questions.json"""
    fp = Path(data_path) / "questions.json"
    questions = []
    if fp.exists():
        try:
            with open(fp, "r", encoding="utf-8") as f:
                questions = json.load(f)
        except Exception:
            questions = []
    questions.append({
        "user_id": user_id,
        "name": name,
        "text": text[:500],  # cap pour éviter gros JSON
        "date": datetime.utcnow().isoformat()
    })
    # Garde seulement les 1000 dernières pour ne pas exploser le fichier
    questions = questions[-1000:]
    try:
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(questions, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Erreur écriture questions.json: {e}")


def load_recent_questions(data_path: str, days: int = 14) -> list:
    """Charge les questions des N derniers jours"""
    fp = Path(data_path) / "questions.json"
    if not fp.exists():
        return []
    try:
        with open(fp, "r", encoding="utf-8") as f:
            questions = json.load(f)
    except Exception:
        return []
    cutoff = datetime.utcnow() - timedelta(days=days)
    recent = []
    for q in questions:
        try:
            d = datetime.fromisoformat(q.get("date", ""))
            if d >= cutoff:
                recent.append(q)
        except Exception:
            recent.append(q)
    return recent


def load_scripts(data_path: str) -> dict:
    """Charge le dernier batch de scripts TikTok généré"""
    fp = Path(data_path) / "tiktok_scripts.json"
    if not fp.exists():
        return {"scripts": [], "generated_at": None, "question_count": 0}
    try:
        with open(fp, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"scripts": [], "generated_at": None, "question_count": 0}


def save_scripts(data_path: str, scripts_data: dict):
    fp = Path(data_path) / "tiktok_scripts.json"
    try:
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(scripts_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Erreur écriture tiktok_scripts.json: {e}")


PROMPT_TEMPLATE = """Tu es Alex Diome, entrepreneur africain de 28 ans basé entre Douala et Paris, qui aide des Africains et la diaspora à démarrer un business d'import depuis la Chine (Alibaba, 1688). Ton style sur TikTok :

- Hook scroll-stop en moins de 3 secondes
- Storytelling direct, vocabulaire simple, parlé, accessible
- Chiffres concrets en FCFA et euros
- Références africaines authentiques (Douala, Dakar, Abidjan, marché Sandaga, MTN/Orange Money)
- Pas de bullshit, pas de bla-bla américain, pas de "game-changer" ni "disrupt"
- Ton chaleureux mais ferme, le contraire d'un guru
- CTA final clair

Voici les vraies questions que mes prospects et clients m'ont posées sur Telegram ces dernières semaines :

{questions_block}

GÉNÈRE 5 SCRIPTS TIKTOK qui répondent aux objections / peurs / curiosités LES PLUS FRÉQUENTES dans ces questions.

Chaque script doit faire 45 à 70 secondes max (200-280 mots). Format :

Retourne UNIQUEMENT du JSON valide, sans texte avant ni après. Schema strict :

{{
  "scripts": [
    {{
      "titre": "titre court interne (5-8 mots)",
      "objection_visee": "l'objection ou question concrète traitée, en 1 phrase",
      "hook": "phrase d'ouverture, max 14 mots, scroll-stop",
      "script": "le script complet en français, marqueurs de pause [PAUSE] et de cuts [CUT] pour le montage",
      "cta": "appel à l'action final, 1 phrase",
      "hashtags": "5 à 7 hashtags séparés par espaces, sans #"
    }}
  ]
}}
"""


async def generate_scripts(
    data_path: str,
    api_key: str,
    model: str = "claude-haiku-4-5-20251001",
    days: int = 14,
    min_questions: int = 5
) -> dict:
    """Appelle Claude API pour générer 5 scripts TikTok depuis les questions récentes."""
    if AsyncAnthropic is None:
        return {"error": "Lib anthropic non installée — pip install anthropic"}
    if not api_key:
        return {"error": "ANTHROPIC_API_KEY non configurée"}

    questions = load_recent_questions(data_path, days=days)
    if len(questions) < min_questions:
        return {
            "error": f"Pas assez de questions ({len(questions)}/{min_questions} requis). "
                     f"Patiente que tes clients posent plus de questions sur Telegram."
        }

    questions_block = "\n".join(
        f"- {q.get('text', '').strip()}" for q in questions if q.get('text')
    )
    prompt = PROMPT_TEMPLATE.format(questions_block=questions_block)

    client = AsyncAnthropic(api_key=api_key)
    try:
        msg = await client.messages.create(
            model=model,
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}]
        )
        raw = msg.content[0].text.strip()

        # Parse JSON robuste — Claude peut entourer de ```json ... ```
        match = re.search(r"\{[\s\S]*\}", raw)
        if not match:
            return {"error": "Réponse Claude non-JSON", "raw": raw[:500]}
        data = json.loads(match.group(0))

        result = {
            "scripts": data.get("scripts", []),
            "generated_at": datetime.utcnow().isoformat(),
            "question_count": len(questions),
            "model": model
        }
        save_scripts(data_path, result)
        logger.info(f"✅ {len(result['scripts'])} scripts générés depuis {len(questions)} questions")
        return result
    except Exception as e:
        logger.error(f"Erreur Claude API: {e}")
        return {"error": f"Erreur API: {str(e)[:200]}"}


def render_scripts_html(scripts_data: dict, regen_url: str) -> str:
    """Génère la page HTML des scripts TikTok"""
    scripts = scripts_data.get("scripts", [])
    generated_at = scripts_data.get("generated_at", "")
    question_count = scripts_data.get("question_count", 0)

    if not scripts:
        empty_html = """
<div style="background:#141414;border:1px solid #232323;border-radius:10px;padding:24px;text-align:center;color:#a1a1aa">
<p style="font-size:14px;margin-bottom:14px">Aucun script généré pour l'instant.</p>
<p style="font-size:12px;color:#71717a">Les scripts sont créés à partir des questions que tes clients posent dans le bot Telegram. Plus tu as de questions, plus les scripts seront ciblés.</p>
</div>
"""
        cards_html = empty_html
    else:
        cards = []
        for i, s in enumerate(scripts, 1):
            from html import escape
            titre = escape(s.get("titre", f"Script {i}"))
            objection = escape(s.get("objection_visee", ""))
            hook = escape(s.get("hook", ""))
            script = escape(s.get("script", "")).replace("\n", "<br>")
            cta = escape(s.get("cta", ""))
            hashtags = escape(s.get("hashtags", ""))
            cards.append(f"""
<div style="background:#141414;border:1px solid #232323;border-radius:10px;padding:18px;margin-bottom:14px">
<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px">
<div style="font-weight:800;color:#D4AF37;font-size:14px">#{i} · {titre}</div>
<div style="font-size:10px;color:#71717a;text-transform:uppercase;letter-spacing:1px">TikTok 60s</div>
</div>
<div style="font-size:11px;color:#a1a1aa;margin-bottom:14px;font-style:italic">▸ {objection}</div>
<div style="background:#0a0a0a;padding:10px 12px;border-radius:6px;border-left:3px solid #D4AF37;margin-bottom:12px">
<div style="font-size:10px;color:#D4AF37;text-transform:uppercase;letter-spacing:1.5px;font-weight:700;margin-bottom:5px">HOOK</div>
<div style="font-size:15px;font-weight:600;color:#f5f5f5;line-height:1.4">"{hook}"</div>
</div>
<div style="font-size:13px;color:#e4e4e7;line-height:1.6;margin-bottom:12px">{script}</div>
<div style="background:#0a0a0a;padding:10px 12px;border-radius:6px;border-left:3px solid #4ade80;margin-bottom:10px">
<div style="font-size:10px;color:#4ade80;text-transform:uppercase;letter-spacing:1.5px;font-weight:700;margin-bottom:5px">CTA</div>
<div style="font-size:13px;color:#f5f5f5">{cta}</div>
</div>
<div style="font-size:11px;color:#a1a1aa;word-break:break-all">#{hashtags.replace(' ', ' #')}</div>
</div>
""")
        cards_html = "\n".join(cards)

    refresh_btn = f"""
<form method="POST" action="{regen_url}" style="display:inline">
<button type="submit" style="background:#D4AF37;color:#0a0a0a;border:none;padding:10px 20px;border-radius:6px;font-weight:700;cursor:pointer;font-size:12px;letter-spacing:0.5px;text-transform:uppercase">
↻ Regénérer 5 nouveaux scripts
</button>
</form>"""

    meta = ""
    if generated_at:
        meta = f"""<div style="font-size:11px;color:#71717a;margin-bottom:18px">
Généré le {generated_at[:16].replace('T', ' à ')} UTC · basé sur {question_count} questions clients
</div>"""

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#0a0a0a">
<title>Scripts TikTok — Alex Diome</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#0a0a0a;color:#f5f5f5;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:18px;min-height:100vh}}
.container{{max-width:780px;margin:0 auto}}
header{{padding-bottom:16px;border-bottom:1px solid #2a2a2a;margin-bottom:22px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px}}
h1{{font-size:18px;color:#D4AF37;font-weight:800;letter-spacing:1px}}
a{{color:#D4AF37;text-decoration:none;font-size:12px}}
a:hover{{text-decoration:underline}}
</style>
</head>
<body>
<div class="container">
<header>
<div>
<h1>★ SCRIPTS TIKTOK · ALEX DIOME</h1>
<a href="javascript:history.back()">← Retour dashboard</a>
</div>
{refresh_btn}
</header>
{meta}
{cards_html}
<p style="text-align:center;color:#71717a;font-size:10px;margin-top:24px">Généré par Claude · basé sur les vraies questions de tes clients Telegram</p>
</div>
</body>
</html>"""
