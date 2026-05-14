#!/usr/bin/env python3
"""
Dashboard web Alex Diome — affiche les KPIs du funnel
Servi par le serveur aiohttp du bot_suivi sur /dashboard?key=...
"""

from datetime import datetime
from html import escape


def compute_stats(clients_db: dict, purchases: dict) -> dict:
    """Agrège les données en KPIs pour le dashboard."""
    total_sales = len(purchases)
    claimed = sum(1 for p in purchases.values() if p.get("claimed"))
    unclaimed_count = total_sales - claimed

    # Revenue (Gumroad envoie le prix en cents, parfois en string)
    total_revenue_cents = 0
    for p in purchases.values():
        try:
            total_revenue_cents += int(p.get("price", "0") or "0")
        except (ValueError, TypeError):
            pass
    total_revenue_eur = total_revenue_cents / 100

    # Funnel séquence : combien à chaque jour
    funnel = {i: 0 for i in range(1, 9)}  # 1-7 jours + 8 = terminé
    for c in clients_db.values():
        day = c.get("day_sequence", 1)
        bucket = min(day, 8)
        funnel[bucket] += 1

    in_sequence = len(clients_db)
    upsell_offered = sum(1 for c in clients_db.values() if c.get("upsell_offered"))
    completed = sum(1 for c in clients_db.values() if c.get("day_sequence", 1) > 7)

    activation_rate = (claimed / total_sales * 100) if total_sales else 0
    completion_rate = (completed / claimed * 100) if claimed else 0
    upsell_rate = (upsell_offered / completed * 100) if completed else 0

    recent_sales = sorted(
        [{"sale_id": sid, **p} for sid, p in purchases.items()],
        key=lambda x: x.get("date", ""),
        reverse=True
    )[:15]

    unclaimed_list = sorted(
        [{"sale_id": sid, **p} for sid, p in purchases.items() if not p.get("claimed")],
        key=lambda x: x.get("date", ""),
        reverse=True
    )[:25]

    return {
        "total_sales": total_sales,
        "claimed": claimed,
        "unclaimed_count": unclaimed_count,
        "in_sequence": in_sequence,
        "upsell_offered": upsell_offered,
        "completed": completed,
        "activation_rate": activation_rate,
        "completion_rate": completion_rate,
        "upsell_rate": upsell_rate,
        "total_revenue_eur": total_revenue_eur,
        "funnel": funnel,
        "recent_sales": recent_sales,
        "unclaimed_list": unclaimed_list,
        "last_refresh": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    }


def render_dashboard(stats: dict, bot_username: str, dashboard_key: str = "") -> str:
    """Génère le HTML du dashboard à partir des stats."""

    # Couleur taux d'activation
    ar = stats["activation_rate"]
    ar_color = "#4ade80" if ar >= 70 else "#fbbf24" if ar >= 50 else "#f87171"

    # Funnel bars
    funnel = stats["funnel"]
    max_count = max(funnel.values()) if funnel else 1
    if max_count == 0:
        max_count = 1
    funnel_rows = []
    labels = {1: "J1", 2: "J2", 3: "J3", 4: "J4", 5: "J5", 6: "J6", 7: "J7", 8: "Fini"}
    for day in range(1, 9):
        count = funnel.get(day, 0)
        width = (count / max_count * 100)
        funnel_rows.append(
            f'<div class="frow"><span class="flbl">{labels[day]}</span>'
            f'<div class="bar"><div class="fill" style="width:{width:.0f}%"></div></div>'
            f'<span class="fcnt">{count}</span></div>'
        )
    funnel_html = "\n".join(funnel_rows)

    # Unclaimed list
    if stats["unclaimed_list"]:
        unclaimed_items = "\n".join(
            f'<li><div class="uname">{escape(u.get("name") or "—")}</div>'
            f'<div class="umail">{escape(u.get("email") or "—")} · {escape(str(u.get("price") or ""))}</div>'
            f'<code class="ulink" data-link="https://t.me/{bot_username}?start={escape(u["sale_id"])}">'
            f'https://t.me/{bot_username}?start={escape(u["sale_id"])}</code></li>'
            for u in stats["unclaimed_list"]
        )
    else:
        unclaimed_items = '<li class="empty">Tous les achats sont activés ✅</li>'

    # Recent sales table
    if stats["recent_sales"]:
        sales_rows = "\n".join(
            f'<tr><td>{escape(s.get("name") or "—")}</td>'
            f'<td>{escape(s.get("email") or "—")}</td>'
            f'<td>{escape(str(s.get("price") or ""))}</td>'
            f'<td>{"✅" if s.get("claimed") else "⏳"}</td></tr>'
            for s in stats["recent_sales"]
        )
    else:
        sales_rows = '<tr><td colspan="4" class="empty">Aucune vente enregistrée.</td></tr>'

    css = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0a0a0a;color:#f5f5f5;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:18px;min-height:100vh;-webkit-font-smoothing:antialiased}
.container{max-width:1100px;margin:0 auto}
header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:24px;padding-bottom:16px;border-bottom:1px solid #2a2a2a}
.brand h1{font-size:20px;color:#D4AF37;font-weight:800;letter-spacing:1px;margin-bottom:4px}
.brand .sub{font-size:12px;color:#71717a}
h2{font-size:11px;color:#D4AF37;font-weight:700;text-transform:uppercase;letter-spacing:2.5px;margin:24px 0 12px}
.muted{color:#a1a1aa;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.card{background:#141414;border:1px solid #232323;border-radius:10px;padding:14px 16px}
.card .label{font-size:10px;color:#a1a1aa;text-transform:uppercase;letter-spacing:1.5px;margin-bottom:8px;font-weight:600}
.card .value{font-size:24px;font-weight:800;color:#f5f5f5;line-height:1}
.card .sub{font-size:11px;color:#71717a;margin-top:6px}
.card.gold{border-color:#D4AF37}
.card.gold .value{color:#D4AF37}
.activation{font-size:30px;font-weight:900;line-height:1}
.frow{display:grid;grid-template-columns:42px 1fr 40px;gap:10px;align-items:center;padding:7px 0;font-size:13px}
.flbl{color:#D4AF37;font-weight:700;font-size:12px}
.fcnt{text-align:right;color:#f5f5f5;font-weight:700;font-size:13px}
.bar{background:#1a1a1a;border-radius:3px;height:12px;overflow:hidden}
.fill{background:linear-gradient(90deg,#D4AF37,#b8961e);height:100%;transition:width .3s}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:#a1a1aa;font-weight:600;padding:8px 4px;border-bottom:1px solid #2a2a2a;text-transform:uppercase;font-size:10px;letter-spacing:1.2px}
td{padding:10px 4px;border-bottom:1px solid #1a1a1a;color:#e4e4e7}
.empty{color:#71717a;text-align:center;padding:20px;font-style:italic}
ul{list-style:none}
ul li{padding:12px 14px;background:#141414;border:1px solid #232323;border-radius:8px;margin-bottom:8px;font-size:13px}
.uname{font-weight:700;color:#f5f5f5;margin-bottom:2px}
.umail{font-size:12px;color:#a1a1aa;margin-bottom:8px}
ul li code{display:block;font-size:11px;color:#D4AF37;word-break:break-all;padding:7px 9px;background:#0a0a0a;border:1px solid #1f1f1f;border-radius:5px;cursor:pointer;font-family:"SF Mono",Monaco,monospace}
ul li code:hover{background:#1a1a1a;border-color:#D4AF37}
ul li code.copied{color:#4ade80;border-color:#4ade80}
.refresh-btn{background:#D4AF37;color:#0a0a0a;border:none;padding:9px 18px;border-radius:6px;font-weight:700;cursor:pointer;font-size:12px;letter-spacing:0.5px;text-transform:uppercase}
.refresh-btn:hover{background:#fbbf24}
@media (max-width:600px){
  body{padding:12px}
  .brand h1{font-size:17px}
  .card .value{font-size:21px}
  .activation{font-size:26px}
}
"""

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#0a0a0a">
<title>Alex Diome — Dashboard</title>
<style>{css}</style>
</head>
<body>
<div class="container">

<header>
<div class="brand">
<h1>★ ALEX DIOME — DASHBOARD</h1>
<div class="sub">Dernier refresh : {stats["last_refresh"]}</div>
</div>
<div style="display:flex;gap:8px">
<a href="/tiktok?key={dashboard_key}" style="background:transparent;color:#D4AF37;border:1px solid #D4AF37;padding:9px 14px;border-radius:6px;font-weight:700;cursor:pointer;font-size:12px;letter-spacing:0.5px;text-transform:uppercase;text-decoration:none">★ Scripts TikTok</a>
<button class="refresh-btn" onclick="location.reload()">↻ Actualiser</button>
</div>
</header>

<h2>Performance commerciale</h2>
<div class="grid">

<div class="card gold">
<div class="label">Ventes totales</div>
<div class="value">{stats["total_sales"]}</div>
<div class="sub">≈ {stats["total_revenue_eur"]:.2f} €</div>
</div>

<div class="card">
<div class="label">Activations</div>
<div class="value">{stats["claimed"]}</div>
<div class="sub">{stats["unclaimed_count"]} en attente</div>
</div>

<div class="card">
<div class="label">Taux activation</div>
<div class="activation" style="color:{ar_color}">{stats["activation_rate"]:.0f}%</div>
</div>

<div class="card">
<div class="label">En séquence</div>
<div class="value">{stats["in_sequence"]}</div>
</div>

<div class="card">
<div class="label">Séquence finie</div>
<div class="value">{stats["completed"]}</div>
<div class="sub">{stats["completion_rate"]:.0f}% des activés</div>
</div>

<div class="card">
<div class="label">Upsell proposé</div>
<div class="value">{stats["upsell_offered"]}</div>
<div class="sub">{stats["upsell_rate"]:.0f}% des terminés</div>
</div>

</div>

<h2>Funnel séquence 7 jours</h2>
<div class="card">
{funnel_html}
</div>

<h2>À RELANCER · {stats["unclaimed_count"]} achats non activés</h2>
<ul>
{unclaimed_items}
</ul>

<h2>Dernières ventes</h2>
<div class="card">
<table>
<thead><tr><th>Nom</th><th>Email</th><th>Prix</th><th>Statut</th></tr></thead>
<tbody>
{sales_rows}
</tbody>
</table>
</div>

<p class="muted" style="text-align:center;margin:28px 0 12px;font-size:11px">
Bot suivi · Railway · clic sur un lien = copie automatique
</p>

</div>

<script>
document.querySelectorAll('code.ulink').forEach(c=>{{
  c.addEventListener('click',()=>{{
    const link=c.getAttribute('data-link');
    navigator.clipboard.writeText(link).then(()=>{{
      const orig=c.textContent;
      c.textContent='✓ Copié — colle dans WhatsApp/email';
      c.classList.add('copied');
      setTimeout(()=>{{c.textContent=orig;c.classList.remove('copied');}},1800);
    }});
  }});
}});
</script>
</body>
</html>"""
    return html
