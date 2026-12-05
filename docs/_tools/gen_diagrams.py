# -*- coding: utf-8 -*-
"""Генерация диаграмм для ЛР3: архитектура, две диаграммы последовательности,
а также исходник docs/architecture.drawio с тремя страницами.
"""
from __future__ import annotations

import html
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.dirname(os.path.abspath(__file__))  # docs/_tools
DOCS = os.path.dirname(DOCS)  # docs

plt.rcParams["font.family"] = "DejaVu Sans"

C_TEXT = "#0f172a"
C_MUTED = "#475569"
C_SYNC = "#1d4ed8"
C_ASYNC = "#b45309"
C_RETURN = "#64748b"
C_STORE = "#f1f5f9"
C_EDGE = "#94a3b8"


def box(ax, x, y, w, h, text, fc, ec, fs=9, bold=False, sub=None, z=2):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.08",
        linewidth=1.1, edgecolor=ec, facecolor=fc, zorder=z,
    )
    ax.add_patch(p)
    if sub:
        ax.text(x + w / 2, y + h * 0.62, text, ha="center", va="center",
                fontsize=fs, color=C_TEXT, fontweight="bold" if bold else "normal", zorder=z + 1)
        ax.text(x + w / 2, y + h * 0.27, sub, ha="center", va="center",
                fontsize=fs - 1.2, color=C_MUTED, zorder=z + 1)
    else:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
                fontsize=fs, color=C_TEXT, fontweight="bold" if bold else "normal",
                zorder=z + 1, linespacing=1.25)


def arrow(ax, p1, p2, color=C_SYNC, dashed=False, lw=1.3, rad=0.0, style="-|>", z=3):
    a = FancyArrowPatch(
        p1, p2, arrowstyle=style, mutation_scale=11, linewidth=lw,
        color=color, linestyle=(0, (4, 3)) if dashed else "solid",
        connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2, zorder=z,
    )
    ax.add_patch(a)


def arch_png():
    fig = plt.figure(figsize=(18, 11), dpi=160)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 18)
    ax.set_ylim(0, 11)
    ax.axis("off")

    # Клиент, Gateway, Keycloak
    box(ax, 0.4, 9.5, 2.4, 0.95, "Клиент", "#dbeafe", "#1e40af", fs=11, bold=True,
        sub="web / mobile")
    box(ax, 3.4, 9.5, 3.0, 0.95, "API Gateway (Kong)", "#e0e7ff", "#4338ca", fs=10, bold=True,
        sub="routing · JWT · rate limit")
    box(ax, 7.0, 9.5, 3.0, 0.95, "Keycloak", "#ede9fe", "#6d28d9", fs=11, bold=True,
        sub="OAuth 2.0 / OIDC")

    arrow(ax, (2.8, 9.975), (3.4, 9.975))
    ax.text(3.1, 10.06, "HTTPS", ha="center", va="bottom", fontsize=7.5, color=C_MUTED)
    arrow(ax, (6.4, 9.975), (7.0, 9.975), dashed=True, color="#6d28d9")
    ax.text(6.7, 10.06, "JWKS", ha="center", va="bottom", fontsize=7.5, color=C_MUTED)

    # Контейнер бизнес-сервисов
    ax.add_patch(Rectangle((0.4, 3.75), 13.4, 5.35, fill=False, edgecolor="#334155",
                           linewidth=1.4, linestyle=(0, (6, 4)), zorder=1))
    ax.text(0.62, 8.98, "Бизнес-сервисы · у каждого собственное хранилище",
            fontsize=10, fontweight="bold", color="#334155", va="top", zorder=4)

    arrow(ax, (4.9, 9.5), (8.6, 9.15), color=C_SYNC)
    ax.text(6.55, 9.22, "маршрутизация /api/v1/**",
            fontsize=7.2, color=C_MUTED, va="bottom",
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.95))

    cols = [0.75, 5.35, 9.95]
    sw = 3.6
    svc = [
        # (col, y, title, subtitle, store)
        (0, 7.45, "catalog-service", "рестораны · меню · стоп-лист",
         "PostgreSQL · Redis\nElasticsearch · MinIO"),
        (1, 7.45, "order-service", "заказы · корзина · статусы",
         "PostgreSQL\n+ transactional outbox"),
        (2, 7.45, "payment-service", "платежи · возвраты · аудит",
         "PostgreSQL"),
        (0, 4.9, "delivery-service", "курьеры · назначение · трекинг",
         "PostgreSQL · Redis GEO"),
        (1, 4.9, "promo-service", "промокоды · лояльность",
         "PostgreSQL"),
        (2, 4.9, "notification-service", "email · SMS · push",
         "MongoDB"),
    ]
    for col, y, title, sub, store in svc:
        x = cols[col]
        box(ax, x, y, sw, 1.0, title, "#dcfce7", "#15803d", fs=10, bold=True, sub=sub)
        box(ax, x, y - 0.85, sw, 0.55, store, C_STORE, C_EDGE, fs=7.6)
        arrow(ax, (x + sw / 2, y - 0.02), (x + sw / 2, y - 0.3),
              color=C_EDGE, style="-", lw=1.0, z=2)

    # Синхронные вызовы между сервисами
    arrow(ax, (5.35, 7.95), (4.37, 7.95), color=C_SYNC)
    ax.text(4.86, 8.04, "menu/validate", ha="center", va="bottom", fontsize=6.8, color=C_SYNC)

    arrow(ax, (8.95, 7.95), (9.95, 7.95), color=C_SYNC)
    ax.text(9.45, 8.04, "payments", ha="center", va="bottom", fontsize=6.8, color=C_SYNC)

    # order -> promo: обход по свободному коридору между колонками
    ax.plot([5.36, 5.05, 5.05, 5.38], [7.62, 7.62, 6.18, 6.18],
            color=C_SYNC, linewidth=1.2, zorder=3)
    arrow(ax, (5.05, 6.25), (5.38, 6.0), color=C_SYNC, lw=1.2)
    ax.text(4.95, 6.9, "promo/validate", rotation=90, ha="right", va="center",
            fontsize=6.6, color=C_SYNC,
            bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.9))

    # delivery -> order: актуальные данные выдачи
    ax.plot([4.35, 4.47, 4.47, 5.45], [5.4, 5.4, 7.3, 7.3],
            color=C_SYNC, linewidth=1.2, zorder=3)
    arrow(ax, (5.45, 7.3), (5.72, 7.43), color=C_SYNC, lw=1.2)
    ax.text(4.95, 7.33, "pickup", ha="center", va="bottom", fontsize=6.4,
            color=C_SYNC,
            bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))

    # Внешние системы
    box(ax, 14.1, 7.45, 3.5, 1.0, "ЮKassa", "#fee2e2", "#b91c1c", fs=10, bold=True,
        sub="внешний платёжный шлюз")
    box(ax, 14.1, 4.9, 3.5, 1.0, "FCM / SMS.ru", "#fee2e2", "#b91c1c", fs=10, bold=True,
        sub="push и SMS")
    box(ax, 0.75, 1.55, 3.5, 0.9, "Яндекс.Карты", "#fee2e2", "#b91c1c", fs=9.5, bold=True,
        sub="геокодинг и маршруты")

    arrow(ax, (13.56, 7.95), (14.1, 7.95), color=C_SYNC)
    ax.text(13.83, 8.03, "HTTPS", ha="center", va="bottom", fontsize=6.8, color=C_MUTED)
    arrow(ax, (13.56, 5.4), (14.1, 5.4), color=C_SYNC)
    ax.text(13.83, 5.48, "REST", ha="center", va="bottom", fontsize=6.8, color=C_MUTED)

    # delivery -> карты (обход слева, не пересекая хранилище)
    ax.plot([0.75, 0.55, 0.55], [5.4, 5.4, 2.0], color=C_SYNC, linewidth=1.3, zorder=3)
    arrow(ax, (0.55, 2.0), (0.75, 2.0), color=C_SYNC, lw=1.3)
    ax.text(0.68, 3.35, "REST: маршрут и ETA", rotation=90, ha="left", va="center",
            fontsize=6.6, color=C_MUTED,
            bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.95))

    # Kafka
    box(ax, 4.9, 2.2, 8.1, 0.95,
        "Apache Kafka", "#fef3c7", "#b45309", fs=10.5, bold=True,
        sub="orders · payments · deliveries · promos · promo.commands · notifications")
    arrow(ax, (7.6, 3.73), (7.6, 3.17), color=C_ASYNC, dashed=True, style="<|-|>")
    ax.text(7.72, 3.45, "события (async)", fontsize=7.2, color=C_ASYNC, va="center")

    # Легенда
    ax.plot([0.75, 1.35], [0.72, 0.72], color=C_SYNC, lw=1.5)
    ax.text(1.45, 0.72, "синхронный вызов (REST/HTTPS)", fontsize=8, va="center", color=C_MUTED)
    ax.plot([0.75, 1.35], [0.42, 0.42], color=C_ASYNC, lw=1.5, linestyle=(0, (4, 3)))
    ax.text(1.45, 0.42, "асинхронное событие (Kafka)", fontsize=8, va="center", color=C_MUTED)

    ax.text(17.7, 0.42, "FoodFlow · ЛР3", fontsize=8, color="#94a3b8", ha="right")

    fig.savefig(os.path.join(DOCS, "architecture.png"), dpi=160,
                facecolor="white", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    print("OK docs/architecture.png")


PARTICIPANTS = ["Клиент", "API Gateway", "order-service", "catalog-service",
                "promo-service", "payment-service", "delivery-service", "notification-service"]


def _participants(ax):
    x0, dx = 1.2, 2.35
    xs = [x0 + i * dx for i in range(len(PARTICIPANTS))]
    for i, (name, x) in enumerate(zip(PARTICIPANTS, xs)):
        fc = "#dbeafe" if i == 0 else ("#e0e7ff" if i == 1 else "#dcfce7")
        ec = "#1e40af" if i == 0 else ("#4338ca" if i == 1 else "#15803d")
        box(ax, x - 1.0, 12.15, 2.0, 0.55, name, fc, ec, fs=8.6, bold=True)
        ax.plot([x, x], [0.45, 12.15], color="#cbd5e1", lw=1.0,
                linestyle=(0, (5, 4)), zorder=1)
    return xs


def sequence_png(filename, title, messages, failure_from=None):
    """messages: list of tuples (kind, i, j, text).
    kind: sync | return | async | self
    """
    fig = plt.figure(figsize=(20, 13.5), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 18.9)
    ax.set_ylim(0, 13.2)
    ax.axis("off")

    ax.text(0.35, 12.95, title, fontsize=14, fontweight="bold", color="#0f172a", va="center")
    xs = _participants(ax)

    n = len(messages)
    start, bottom = 11.55, 0.85
    step = min(0.47, (start - bottom) / max(n - 1, 1))
    ys = [start - k * step for k in range(n)]

    if failure_from is not None:
        y_top = ys[failure_from - 1] + step * 0.55
        ax.add_patch(Rectangle((0.45, 0.5), 17.7, y_top - 0.5,
                               facecolor="#fef2f2", edgecolor="none", zorder=0))
        ax.text(0.6, y_top - 0.12, "Компенсации саги", fontsize=8.5,
                color="#b91c1c", va="top", fontweight="bold", zorder=1)

    for k, (kind, i, j, text) in enumerate(messages, 1):
        y = ys[k - 1]
        if kind == "self":
            x = xs[i]
            ax.add_patch(FancyArrowPatch((x, y + 0.06), (x + 0.45, y + 0.06),
                                         arrowstyle="-|>", mutation_scale=8,
                                         color=C_ASYNC, lw=1.0, zorder=3))
            ax.plot([x + 0.45, x + 0.45], [y + 0.06, y - 0.12], color=C_ASYNC, lw=1.0, zorder=3)
            arrow(ax, (x + 0.45, y - 0.12), (x, y - 0.12), color=C_ASYNC, lw=1.0)
            ax.text(x + 0.55, y - 0.03, f"{k}. {text}", fontsize=7.2, va="center",
                    color="#7c2d12", zorder=4)
            continue

        color = C_SYNC if kind == "sync" else (C_RETURN if kind == "return" else C_ASYNC)
        dashed = kind != "sync"
        arrow(ax, (xs[i], y), (xs[j], y), color=color, dashed=dashed, lw=1.15)
        label = f"{k}. {text}"
        mx = (xs[i] + xs[j]) / 2
        ax.text(mx, y + 0.045, label, ha="center", va="bottom", fontsize=7.3,
                color="#1e3a8a" if kind == "sync" else ("#7c2d12" if kind == "async" else C_MUTED),
                bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.85),
                zorder=4)

    # Легенда
    ax.plot([0.6, 1.1], [0.2, 0.2], color=C_SYNC, lw=1.4)
    ax.text(1.18, 0.2, "запрос (sync)", fontsize=7.2, va="center", color=C_MUTED)
    ax.plot([2.15, 2.65], [0.2, 0.2], color=C_RETURN, lw=1.4, linestyle=(0, (3, 2)))
    ax.text(2.73, 0.2, "ответ", fontsize=7.2, va="center", color=C_MUTED)
    ax.plot([3.55, 4.05], [0.2, 0.2], color=C_ASYNC, lw=1.4, linestyle=(0, (4, 3)))
    ax.text(4.13, 0.2, "событие / команда (Kafka)", fontsize=7.2, va="center", color=C_MUTED)
    ax.text(18.25, 0.2, "FoodFlow · ЛР3", fontsize=7.2, va="center", ha="right", color="#94a3b8")

    fig.savefig(os.path.join(DOCS, filename), dpi=150, facecolor="white",
                bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    print("OK docs/" + filename)


# ---------------------------------------------------------------------------
# draw.io: исходник схем (3 страницы)
# ---------------------------------------------------------------------------

class DrawioPage:
    def __init__(self, name):
        self.name = name
        self.cells = []

    def rect(self, cid, value, x, y, w, h, fc="#ffffff", ec="#334155", fs=11, bold=False, dashed=False):
        style = (
            f"rounded=1;whiteSpace=wrap;html=1;fillColor={fc};strokeColor={ec};"
            f"fontSize={fs};fontStyle={1 if bold else 0};"
            + ("dashed=1;" if dashed else "")
        )
        self.cells.append(
            f'<mxCell id="{cid}" value="{html.escape(value)}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )

    def edge(self, cid, value, pts, dashed=False, color="#1d4ed8", both=False, fs=9):
        style = (
            "endArrow=block;html=1;rounded=1;strokeColor=" + color + ";"
            f"fontSize={fs};"
            + ("dashed=1;" if dashed else "")
            + ("startArrow=block;startFill=1;" if both else "")
        )
        (sx, sy), (tx, ty) = pts[0], pts[-1]
        waypoints = "".join(
            f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts[1:-1]
        )
        self.cells.append(
            f'<mxCell id="{cid}" value="{html.escape(value)}" style="{style}" edge="1" parent="1">'
            f'<mxGeometry relative="1" as="geometry">'
            f'<mxPoint x="{sx}" y="{sy}" as="sourcePoint"/>'
            f'<mxPoint x="{tx}" y="{ty}" as="targetPoint"/>'
            + (f'<Array as="points">{waypoints}</Array>' if waypoints else "")
            + "</mxGeometry></mxCell>"
        )


def build_drawio():
    # Page 1: architecture (координаты в пикселях, 1 unit = 60 px)
    p1 = DrawioPage("Архитектура контейнеров")
    S = 60
    def r(cid, text, x, y, w, h, fc="#dcfce7", ec="#15803d", fs=12, bold=True, dashed=False):
        p1.rect(cid, text, x * S, y * S, w * S, h * S, fc, ec, fs, bold, dashed)

    r("client", "Клиент<br>web / mobile", 0.4, 9.5, 2.4, 0.9, "#dbeafe", "#1e40af")
    r("gw", "API Gateway (Kong)<br>routing · JWT · rate limit", 3.4, 9.5, 3.0, 0.9, "#e0e7ff", "#4338ca")
    r("kc", "Keycloak<br>OAuth 2.0 / OIDC", 7.0, 9.5, 3.0, 0.9, "#ede9fe", "#6d28d9")
    r("boundary", "Бизнес-сервисы · у каждого собственное хранилище", 0.4, 3.75, 13.4, 5.35,
      "#ffffff", "#334155", 12, True, dashed=True)

    svc = [
        ("catalog", "catalog-service<br>рестораны · меню · стоп-лист<br><i>PostgreSQL · Redis · Elasticsearch · MinIO</i>", 0.75, 7.45, "#dcfce7"),
        ("order", "order-service<br>заказы · корзина · статусы<br><i>PostgreSQL + outbox</i>", 5.35, 7.45, "#dcfce7"),
        ("payment", "payment-service<br>платежи · возвраты · аудит<br><i>PostgreSQL</i>", 9.95, 7.45, "#dcfce7"),
        ("delivery", "delivery-service<br>курьеры · назначение · трекинг<br><i>PostgreSQL · Redis GEO</i>", 0.75, 4.9, "#dcfce7"),
        ("promo", "promo-service<br>промокоды · лояльность<br><i>PostgreSQL</i>", 5.35, 4.9, "#dcfce7"),
        ("notification", "notification-service<br>email · SMS · push<br><i>MongoDB</i>", 9.95, 4.9, "#dcfce7"),
    ]
    for cid, text, x, y, fc in svc:
        r(cid, text, x, y, 3.6, 1.55, fc, "#15803d", 11, False)

    r("kafka", "Apache Kafka<br>orders · payments · deliveries · promos · promo.commands · notifications",
      4.9, 2.2, 8.1, 0.95, "#fef3c7", "#b45309", 11, True)
    r("yookassa", "ЮKassa<br>внешний платёжный шлюз", 14.1, 7.45, 3.5, 1.0, "#fee2e2", "#b91c1c")
    r("fcm", "FCM / SMS.ru<br>push и SMS", 14.1, 4.9, 3.5, 1.0, "#fee2e2", "#b91c1c")
    r("maps", "Яндекс.Карты<br>геокодинг и маршруты", 0.75, 1.55, 3.5, 0.9, "#fee2e2", "#b91c1c")

    def e(cid, text, pts, dashed=False, color="#1d4ed8", both=False):
        p1.edge(cid, text, [(x * S, y * S) for x, y in pts], dashed, color, both)

    e("e1", "HTTPS", [(2.8, 9.95), (3.4, 9.95)])
    e("e2", "JWKS", [(6.4, 9.95), (7.0, 9.95)], True, "#6d28d9")
    e("e3", "маршрутизация /api/v1/**", [(4.9, 9.5), (8.6, 9.15)])
    e("e4", "menu/validate", [(5.35, 7.95), (4.37, 7.95)])
    e("e5", "payments", [(8.95, 7.95), (9.95, 7.95)])
    e("e6", "promo/validate", [(5.35, 7.62), (5.05, 7.62), (5.05, 6.18), (5.38, 6.18)])
    e("e6b", "pickup", [(4.35, 5.4), (4.47, 5.4), (4.47, 7.3), (5.45, 7.3), (5.72, 7.43)])
    e("e7", "HTTPS", [(13.55, 7.95), (14.1, 7.95)])
    e("e8", "REST", [(13.55, 5.4), (14.1, 5.4)])
    e("e9", "REST: маршрут и ETA", [(0.75, 5.4), (0.55, 5.4), (0.55, 2.0), (0.75, 2.0)])
    e("e10", "события (async)", [(7.6, 3.75), (7.6, 3.15)], True, "#b45309", True)

    # Pages 2-3: sequence
    def seq_page(name, title, msgs, failure_from=None):
        p = DrawioPage(name)
        xs = [1.2 + i * 2.35 for i in range(len(PARTICIPANTS))]
        for i, (n, x) in enumerate(zip(PARTICIPANTS, xs)):
            fc = "#dbeafe" if i == 0 else ("#e0e7ff" if i == 1 else "#dcfce7")
            ec = "#1e40af" if i == 0 else ("#4338ca" if i == 1 else "#15803d")
            p.rect(f"p{i}", n, x * S - 60, 30, 120, 34, fc, ec, 10, True)
            p.edge(f"life{i}", "", [(x * S, 64), (x * S, 760)], False, "#cbd5e1")
        step = 26
        y = 100
        for k, (kind, i, j, text) in enumerate(msgs, 1):
            color = "#1d4ed8" if kind == "sync" else ("#64748b" if kind == "return" else "#b45309")
            if kind == "self":
                x = xs[i] * S
                p.edge(f"m{k}", f"{k}. {text}",
                       [(x, y), (x + 26, y), (x + 26, y + 10), (x + 2, y + 10)],
                       True, color, False)
            else:
                p.edge(f"m{k}", f"{k}. {text}",
                       [(xs[i] * S, y), (xs[j] * S, y)],
                       kind != "sync", color, False)
            y += step
        p.rect("title", title, 30, 0, 900, 24, "#ffffff", "#ffffff", 13, True)
        return p

    p2 = seq_page("Последовательность · успех",
                  "Успешный сценарий: заказ → оплата → назначение курьера → доставка",
                  SUCCESS_MESSAGES)
    p3 = seq_page("Последовательность · сбой",
                  "Сбой: курьер не найден, компенсации (возврат, освобождение промокода)",
                  FAILURE_MESSAGES, failure_from=16)

    diagrams = []
    for idx, page in enumerate([p1, p2, p3], 1):
        cells = "".join(page.cells)
        diagrams.append(
            f'<diagram id="page{idx}" name="{html.escape(page.name)}">'
            f'<mxGraphModel dx="1600" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" '
            f'connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1654" pageHeight="1169" '
            f'math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
            f"{cells}</root></mxGraphModel></diagram>"
        )
    xml = (
        '<mxfile host="app.diagrams.net" modified="2026-12-05T00:00:00.000Z" agent="FoodFlow" '
        'version="24.0.0" type="device">' + "".join(diagrams) + "</mxfile>"
    )
    path = os.path.join(DOCS, "architecture.drawio")
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    print("OK docs/architecture.drawio")


SUCCESS_MESSAGES = [
    ("sync", 0, 1, "POST /api/v1/orders (Idempotency-Key)"),
    ("sync", 1, 2, "POST /api/v1/orders (JWT: client)"),
    ("sync", 2, 3, "POST /internal/v1/menu/validate"),
    ("return", 3, 2, "200 {valid, totalAmount}"),
    ("sync", 2, 4, "POST /internal/v1/promo-codes/validate (резерв 15 мин)"),
    ("return", 4, 2, "200 {reservationId, discount}"),
    ("self", 2, 2, "создать заказ PENDING_PAYMENT + outbox order.created"),
    ("sync", 2, 5, "POST /internal/v1/payments"),
    ("return", 5, 2, "201 {paymentUrl}"),
    ("return", 2, 1, "201 Order + paymentUrl"),
    ("return", 1, 0, "201 Order + paymentUrl"),
    ("self", 0, 0, "оплата на hosted-странице ЮKassa"),
    ("self", 5, 5, "webhook провайдера: payment.succeeded"),
    ("async", 5, 2, "event payment.completed (topic payments)"),
    ("self", 2, 2, "статус PAID; ресторан принял заказ → order.ready"),
    ("async", 2, 6, "event order.ready (topic orders)"),
    ("self", 6, 6, "подбор курьера по Redis GEO"),
    ("async", 6, 2, "event delivery.courier_assigned"),
    ("async", 6, 7, "event delivery.courier_assigned → push клиенту"),
    ("async", 6, 2, "event delivery.completed"),
    ("async", 2, 4, "event order.completed → начислить баллы"),
    ("async", 2, 7, "event order.completed → чек"),
    ("async", 7, 0, "push: чек и оценка заказа"),
]

FAILURE_MESSAGES = [
    ("sync", 0, 1, "POST /api/v1/orders (Idempotency-Key)"),
    ("sync", 1, 2, "POST /api/v1/orders (JWT: client)"),
    ("sync", 2, 3, "POST /internal/v1/menu/validate"),
    ("return", 3, 2, "200 {valid, totalAmount}"),
    ("sync", 2, 4, "POST /internal/v1/promo-codes/validate (резерв)"),
    ("return", 4, 2, "200 {reservationId, discount}"),
    ("sync", 2, 5, "POST /internal/v1/payments"),
    ("return", 5, 2, "201 {paymentUrl}"),
    ("return", 2, 1, "201 Order + paymentUrl"),
    ("self", 0, 0, "клиент оплачивает заказ"),
    ("self", 5, 5, "webhook: payment.succeeded"),
    ("async", 5, 2, "event payment.completed"),
    ("self", 2, 2, "статус PAID; ресторан принял заказ"),
    ("async", 2, 6, "event order.ready (topic orders)"),
    ("self", 6, 6, "поиск курьера 10 минут — свободных нет"),
    ("async", 6, 2, "event delivery.assignment_failed"),
    ("self", 2, 2, "статус REFUNDING; outbox order.cancelled"),
    ("sync", 2, 5, "POST /internal/v1/payments/{id}/refunds"),
    ("return", 5, 2, "201 Refund (компенсация)"),
    ("async", 5, 7, "event payment.refunded → уведомление"),
    ("async", 2, 4, "command promo.release_requested"),
    ("self", 4, 4, "снять резерв промокода"),
    ("async", 4, 2, "event promo.released"),
    ("async", 2, 7, "event order.cancelled"),
    ("async", 7, 0, "push: курьер не найден, деньги вернутся"),
    ("self", 2, 2, "статус REFUNDED"),
]


if __name__ == "__main__":
    arch_png()
    sequence_png(
        "sequence-success.png",
        "Успешный сценарий: заказ → оплата → курьер → доставка",
        SUCCESS_MESSAGES,
    )
    sequence_png(
        "sequence-failure.png",
        "Сбой: курьер не найден → компенсации (возврат и освобождение промокода)",
        FAILURE_MESSAGES,
        failure_from=16,
    )
    build_drawio()
