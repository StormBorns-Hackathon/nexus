"""Build docs/report/Nexus-Writeup.pdf.

Usage:
    python build_writeup.py [--fonts DIR] [--out PATH]

Needs: reportlab. Fonts (TTF) expected in DIR, or in $NEXUS_FONT_DIR:
    Poppins-Regular.ttf, Poppins-Medium.ttf, Poppins-SemiBold.ttf, Poppins-Bold.ttf
    JetBrainsMono-Regular.ttf, JetBrainsMono-Bold.ttf
(Poppins: Google Fonts. JetBrains Mono: github.com/JetBrains/JetBrainsMono.)
"""

import argparse
import os
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus.flowables import HRFlowable
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageTemplate,
    Paragraph, Preformatted, Spacer, Table, TableStyle,
)

HERE = Path(__file__).resolve().parent

BLACK = colors.black
GREY = colors.HexColor("#595959")
LIGHT = colors.HexColor("#EDEDED")
RULE = colors.HexColor("#BFBFBF")

TITLE = "Nexus"
SUBTITLE = "An autonomous multi-agent pipeline that researches GitHub pull requests and reports to Slack"
META = "Akshat Sipany · 24-hour hackathon, May 2026 · Project write-up"
FOOT_SUB = "Multi-agent PR research pipeline"
LIVE_URL = "https://nexus-frontend-jet.vercel.app"


# ── Fonts ──────────────────────────────────────────────────────────────

def register_fonts(font_dir: Path) -> None:
    files = {
        "Poppins": "Poppins-Regular.ttf",
        "Poppins-Medium": "Poppins-Medium.ttf",
        "Poppins-SemiBold": "Poppins-SemiBold.ttf",
        "Poppins-Bold": "Poppins-Bold.ttf",
        "Mono": "JetBrainsMono-Regular.ttf",
        "Mono-Bold": "JetBrainsMono-Bold.ttf",
    }
    for name, f in files.items():
        path = font_dir / f
        if not path.exists():
            raise SystemExit(f"Missing font: {path}")
        pdfmetrics.registerFont(TTFont(name, str(path)))
    pdfmetrics.registerFontFamily(
        "Poppins", normal="Poppins", bold="Poppins-Bold",
        italic="Poppins", boldItalic="Poppins-Bold",
    )
    pdfmetrics.registerFontFamily(
        "Mono", normal="Mono", bold="Mono-Bold", italic="Mono", boldItalic="Mono-Bold",
    )


# ── Styles ─────────────────────────────────────────────────────────────

def styles():
    s = {}
    s["title"] = ParagraphStyle("title", fontName="Poppins-Bold", fontSize=30, leading=34,
                                textColor=BLACK, spaceAfter=4)
    s["subtitle"] = ParagraphStyle("subtitle", fontName="Poppins-Medium", fontSize=13,
                                   leading=17, textColor=GREY, spaceAfter=3)
    s["meta"] = ParagraphStyle("meta", fontName="Poppins", fontSize=8.2, leading=11,
                               textColor=GREY)
    s["h1"] = ParagraphStyle("h1", fontName="Poppins-Bold", fontSize=15, leading=19,
                             textColor=BLACK, spaceBefore=11, spaceAfter=5)
    s["h2"] = ParagraphStyle("h2", fontName="Poppins-Bold", fontSize=11, leading=14,
                             textColor=BLACK, spaceBefore=6, spaceAfter=3)
    s["body"] = ParagraphStyle("body", fontName="Poppins", fontSize=9.4, leading=14,
                               textColor=BLACK, alignment=TA_LEFT, spaceAfter=5)
    s["bullet"] = ParagraphStyle("bullet", parent=s["body"], leftIndent=11,
                                 bulletIndent=0, bulletFontName="Poppins", spaceAfter=3)
    s["callout"] = ParagraphStyle("callout", parent=s["body"], spaceAfter=0)
    s["cell"] = ParagraphStyle("cell", fontName="Poppins", fontSize=8.4, leading=11,
                               textColor=BLACK)
    s["cellb"] = ParagraphStyle("cellb", parent=s["cell"], fontName="Poppins-Bold")
    s["head"] = ParagraphStyle("head", parent=s["cell"], fontName="Poppins-Bold",
                               textColor=colors.white)
    s["note"] = ParagraphStyle("note", fontName="Poppins", fontSize=7.6, leading=10.5,
                               textColor=GREY, spaceBefore=2, spaceAfter=5)
    s["code"] = ParagraphStyle("code", fontName="Mono", fontSize=8, leading=11,
                               textColor=BLACK)
    return s


ST: dict = {}  # filled in main
ARW = '<font name="Mono">→</font>'


def P(text, style="body"):
    return Paragraph(text, ST[style])


def mono(t):
    return f'<font name="Mono" size="8.4">{t}</font>'


def bullets(items):
    return [Paragraph(t, ST["bullet"], bulletText="•") for t in items]


def table(rows, widths, bold_rows=()):
    data = []
    for i, r in enumerate(rows):
        if i == 0:
            data.append([Paragraph(c, ST["head"]) for c in r])
        else:
            st = "cellb" if i in bold_rows else "cell"
            data.append([Paragraph(c, ST[st]) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1, splitByRow=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), BLACK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.8, BLACK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
    t.setStyle(TableStyle(cmds))
    return t


class Callout(Flowable):
    """Grey box with a thick black bar on the left."""

    def __init__(self, html, width):
        super().__init__()
        self.para = Paragraph(html, ST["callout"])
        self.width = width
        self.pad = 8
        self.bar = 4

    def wrap(self, aW, aH):
        inner = self.width - self.bar - 2 * self.pad
        _, h = self.para.wrap(inner, aH)
        self.height = h + 2 * self.pad
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(LIGHT)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        c.setFillColor(BLACK)
        c.rect(0, 0, self.bar, self.height, stroke=0, fill=1)
        self.para.drawOn(c, self.bar + self.pad, self.pad)


class CodeBlock(Flowable):
    def __init__(self, text, width):
        super().__init__()
        self.pre = Preformatted(text, ST["code"])
        self.width = width
        self.pad = 7

    def wrap(self, aW, aH):
        _, h = self.pre.wrap(self.width - 2 * self.pad, aH)
        self.height = h + 2 * self.pad
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(LIGHT)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        c.setStrokeColor(BLACK)
        c.setLineWidth(1.6)
        c.line(0, 0, 0, self.height)
        self.pre.drawOn(c, self.pad, self.pad)


# ── Architecture diagram ───────────────────────────────────────────────

class ArchDiagram(Flowable):
    H = 216

    def __init__(self, width):
        super().__init__()
        self.width = width
        self.height = self.H

    def wrap(self, aW, aH):
        return self.width, self.height

    # helpers
    def box(self, x, y, w, h, name, tech, entry=False):
        c = self.canv
        c.setLineWidth(0.9)
        c.setStrokeColor(BLACK)
        c.setFillColor(BLACK if entry else colors.white)
        c.roundRect(x, y, w, h, 5, stroke=1, fill=1)
        c.setFillColor(colors.white if entry else BLACK)
        c.setFont("Poppins-Bold", 8.4)
        c.drawCentredString(x + w / 2, y + h / 2 + 2.2, name)
        c.setFillColor(colors.HexColor("#D9D9D9") if entry else GREY)
        c.setFont("Poppins", 6.6)
        c.drawCentredString(x + w / 2, y + h / 2 - 7.6, tech)

    def arrow(self, x1, y1, x2, y2, dashed=False):
        import math
        c = self.canv
        c.setStrokeColor(BLACK)
        c.setFillColor(BLACK)
        c.setLineWidth(0.9)
        c.setDash(3, 2) if dashed else c.setDash()
        ang = math.atan2(y2 - y1, x2 - x1)
        hl = 5.5
        bx, by = x2 - hl * math.cos(ang), y2 - hl * math.sin(ang)
        c.line(x1, y1, bx, by)
        c.setDash()
        p = c.beginPath()
        p.moveTo(x2, y2)
        p.lineTo(bx - 2.6 * math.sin(ang), by + 2.6 * math.cos(ang))
        p.lineTo(bx + 2.6 * math.sin(ang), by - 2.6 * math.cos(ang))
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    def label(self, x, y, text, anchor="middle"):
        c = self.canv
        c.setFillColor(GREY)
        c.setFont("Mono", 6.3)
        if anchor == "middle":
            c.drawCentredString(x, y, text)
        elif anchor == "start":
            c.drawString(x, y, text)
        else:
            c.drawRightString(x, y, text)

    def draw(self):
        c = self.canv
        W = self.width
        bh = 34
        # left column: entry points
        gw = 90
        self.box(0, 165, gw, bh, "GitHub App", "PR / issue opened", entry=True)
        self.box(0, 96, gw, bh, "Dashboard", "React · Vercel")
        # backend
        fx, fw, fy, fh = 165, 100, 100, 40
        self.box(fx, fy, fw, fh, "FastAPI backend", "Python · Render")
        # pipeline frame
        px0, px1, py0, py1 = 281, W, 120, 214
        c.setStrokeColor(GREY)
        c.setLineWidth(0.7)
        c.setDash(2, 2)
        c.roundRect(px0, py0, px1 - px0, py1 - py0, 6, stroke=1, fill=0)
        c.setDash()
        c.setFillColor(GREY)
        c.setFont("Poppins-SemiBold", 7)
        c.drawString(px0 + 6, py1 - 11, "LangGraph StateGraph (background task)")
        c.setFont("Mono", 6.3)
        c.drawString(px0 + 6, py1 - 22, "each agent calls gpt-oss-120b via OpenRouter")
        aw, ay = 57, 140
        gap = (px1 - px0 - 3 * aw - 12) / 2
        ax = [px0 + 6 + i * (aw + gap) for i in range(3)]
        self.box(ax[0], ay, aw, bh, "Planner", "2-4 queries")
        self.box(ax[1], ay, aw, bh, "Researcher", "Tavily × N")
        self.box(ax[2], ay, aw, bh, "Action", "report text")
        for i in range(2):
            self.arrow(ax[i] + aw, ay + bh / 2, ax[i + 1], ay + bh / 2)
        # bottom row: outputs
        oy, ow = 22, 70
        sx = W - ow
        cwx = sx - ow - 20
        self.box(fx + 11, oy, 78, bh, "PostgreSQL", "workflows, steps")
        self.box(cwx, oy, ow, bh, "Custom hooks", "Discord, JSON")
        self.box(sx, oy, ow, bh, "Slack", "mapped channels")

        # main flow (solid)
        self.arrow(gw, 182, fx, fy + fh - 4)
        self.label(gw + 5, 190, "signed webhook", "start")
        self.arrow(fx + fw, fy + 30, ax[0], ay + bh / 2)
        self.label(fx + fw + 3, 112, "run_workflow", "start")
        xs = sx + ow / 2
        self.arrow(xs, ay, xs, oy + bh)
        self.label(xs - 4, 95, "chat.postMessage", "end")
        # secondary flow (dashed)
        self.arrow(gw, 122, fx, 122, dashed=True)
        self.label(gw + 4, 125.5, "trigger / poll", "start")
        self.arrow(fx, 106, gw, 106, dashed=True)
        self.label(gw + 4, 97, "WS steps (JWT)", "start")
        self.arrow(fx + 20, fy, fx + 20, oy + bh, dashed=True)
        self.label(fx + 24, 72, "insert", "start")
        self.arrow(fx + fw - 10, fy, cwx + ow / 2, oy + bh, dashed=True)
        self.label(cwx - 4, 84, "report JSON", "start")


# ── Page decoration ────────────────────────────────────────────────────

def on_page(canv, doc):
    canv.saveState()
    w, _ = A4
    y = 13 * mm
    canv.setStrokeColor(RULE)
    canv.setLineWidth(0.5)
    canv.line(20 * mm, y + 4.5 * mm, w - 20 * mm, y + 4.5 * mm)
    canv.setFont("Poppins-Bold", 7.6)
    canv.setFillColor(BLACK)
    canv.drawString(20 * mm, y, TITLE)
    tw = pdfmetrics.stringWidth(TITLE, "Poppins-Bold", 7.6)
    canv.setFont("Poppins", 7.6)
    canv.setFillColor(GREY)
    canv.drawString(20 * mm + tw + 6, y, FOOT_SUB)
    canv.drawRightString(w - 20 * mm, y, str(doc.page))
    canv.restoreState()


# ── Content ────────────────────────────────────────────────────────────

def heading(text, keep):
    """Section heading kept with the first block that follows it."""
    return [CondPageBreak(60 * mm), KeepTogether([P(text, "h1"), *keep])]


def build(out: Path):
    W = A4[0] - 40 * mm
    story = []

    story += [
        P(TITLE, "title"),
        P(SUBTITLE, "subtitle"),
        P(META, "meta"),
        Spacer(1, 6),
        HRFlowable(width="100%", thickness=0.8, color=BLACK, spaceBefore=0, spaceAfter=0),
        Spacer(1, 8),
        Callout(
            "<b>In one line:</b> a newly opened GitHub pull request or issue goes in; three "
            "LangGraph agents plan the research, search the web and write a summary; a "
            "consistently formatted report comes out in every Slack channel and custom webhook "
            "mapped to that repository, with each agent step recorded for review.", W),
        Spacer(1, 2),
    ]

    # 1. Problem
    story += heading("1. Problem", [P(
        "A new pull request or issue often needs context before anyone can act on it: what a "
        "library or error is, what the change risks, and who should know. Someone has to read it, "
        "research it and post a summary in the right channel. Automating this is hard because the "
        "input is free text, the useful information is usually outside the repository, one repository "
        "can matter to several people in different Slack workspaces, and language models do not "
        "always return valid or well-formatted output.")])
    story.append(P(
        "Nexus does this work without anyone stepping in. A GitHub App sends each new PR or issue to a FastAPI "
        "backend, which verifies it, stores it as a workflow and runs a three-agent pipeline in the "
        "background. The result is posted to every mapped Slack channel and to user-defined webhooks, "
        "and a dashboard shows each run with its full agent trace."))

    # 2. Architecture
    story += heading("2. Architecture", [P(
        "There are two entry points: a signed GitHub webhook and a manual trigger from the dashboard "
        "(paste a PR or issue URL). Both create a <b>Workflow</b> row and start a background task "
        "that runs a linear LangGraph graph, <b>Planner "+ARW+" Researcher "+ARW+" Action</b>. Every agent step "
        "goes through one function, <font name='Mono' size='8.4'>emit_trace</font>, which saves it as "
        "a <b>WorkflowStep</b> row and broadcasts it on a per-workflow WebSocket. The dashboard "
        "subscribes, sends the user's JWT as its first message, and renders steps as they arrive, polling only when the "
        "socket is closed.")])
    story += [
        Spacer(1, 4),
        ArchDiagram(W),
        P("Legend: black box = entry point · solid arrow = main flow · dashed arrow = secondary "
          "flow (manual trigger, polling, persistence, fan-out, WebSocket) · Tavily is the "
          "Researcher's search tool.", "note"),
        table([
            ["Component", "Language", "Responsibility"],
            ["GitHub webhook receiver", "Python (FastAPI)",
             "Verifies HMAC-SHA256 signature, filters 17 actions, creates one workflow on "
             "<i>opened</i>, sends quick notifications"],
            ["Pipeline runner", "Python",
             "Resolves Slack channels and per-workspace tokens, runs the graph, saves status, "
             "fans out to custom webhooks"],
            ["Planner / Researcher / Action", "Python (LangGraph)",
             "Plan 2-4 search queries; parallel Tavily search and synthesis; write report text"],
            ["Trace + WebSocket manager", "Python",
             "Save each step to Postgres; broadcast step events per workflow"],
            ["Integrations API", "Python",
             "JWT + GitHub OAuth, Slack OAuth (several workspaces), repo " + ARW + " channel "
             "mappings, outgoing webhooks"],
            ["Dashboard", "TypeScript (React)",
             "Sign-in, integrations set-up, manual trigger, run list and step-by-step trace"],
            ["PostgreSQL", "SQL", "7 tables: users, workflows, steps, Slack installs, mappings, "
             "monitored repos, custom webhooks"],
        ], [0.27 * W, 0.19 * W, 0.54 * W]),
    ]

    # 3. Design concern
    story += heading("3. Key design concern: keeping an unreliable model out of the control path", [P(
        "The pipeline runs on a free hosted model, so any call can return empty content, invalid "
        "JSON or Markdown that Slack renders badly. The design rule is that the model only "
        "<i>writes text</i>; code decides everything that must be correct.")])
    story += bullets([
        "<b>Routing is code.</b> Which channels receive a report, and with which workspace's bot "
        "token, comes from database mappings, never from model output.",
        "<b>Every agent has a fallback.</b> All three calls use JSON mode. If the Researcher's call "
        "fails, the summary is rebuilt from the PR fields; if the Action call fails, the report "
        "is built from the research summary or the PR body. The pipeline still delivers.",
        "<b>The layout is code.</b> Model text passes through a 9-step regex cleaner that removes "
        "Markdown, then into a fixed Slack template (summary capped at 1,500 characters, "
        "recommended action at 700).",
        "<b>Input is authenticated.</b> GitHub requests are accepted only when the HMAC-SHA256 of the "
        "raw body matches, compared in constant time; otherwise the request gets a 401 before anything is stored.",
    ])

    # 4. Challenge
    story += heading("4. Biggest challenge: one GitHub event, many tenants", [P(
        "Several Nexus users can map the same repository to their own Slack workspaces. The first "
        "webhook handler created <b>one workflow per mapped user</b>, so a single PR started a full "
        "pipeline (three LLM calls plus searches) for each user, giving repeated work and several "
        "traces for one event. Webhooks were also registered per repository with the user's "
        "GitHub token. That needed admin rights on every repository, failed with HTTP 422 when a hook "
        "already existed, and forced all users watching a repository to share one secret, "
        "because GitHub signs each hook's deliveries with a single secret.")])
    story += [
        P("Design options", "h2"),
        table([
            ["Option", "Trade-off"],
            ["One workflow per mapped user (first version)",
             "Simple ownership, but repeats the LLM and search work for each user and splits one event into several traces"],
            ["Per-repository webhooks created with each user's token",
             "No app to install, but needs repo-admin rights, collides with existing hooks (422) and "
             "needs secrets shared across users"],
            ["One workflow per event + GitHub App secret (chosen)",
             "One run and one trace per event; one secret checks every delivery; the pipeline must "
             "resolve channels across all users"],
        ], [0.40 * W, 0.60 * W], bold_rows=(3,)),
    ]
    sol = bullets([
        "<b>One run per event.</b> Only the <i>opened</i> action creates a workflow. Its owner is the "
        "Nexus user whose GitHub username matches the PR author, otherwise the first user who mapped the "
        "repository.",
        "<b>Channel resolution inside the pipeline.</b> The runner loads mappings for the repository "
        "across all users, loads the Slack installations they reference, removes duplicate channel "
        "IDs and attaches each channel's own workspace bot token.",
        "<b>GitHub App verification.</b> Deliveries are checked against a single "
        "<font name='Mono' size='8.4'>GITHUB_APP_WEBHOOK_SECRET</font>; per-repository secrets "
        "remain only as a fallback when it is unset, and the per-repository registration UI was removed.",
        "<b>Normalised names.</b> Repository names from URLs, mixed case or "
        "<font name='Mono' size='8.4'>.git</font> suffixes are reduced to lower-case "
        "<font name='Mono' size='8.4'>owner/repo</font> so lookups match GitHub's payloads.",
    ])
    story += [KeepTogether([P("The solution", "h2"), sol[0]]), *sol[1:]]

    # 5. Core method
    story += heading("5. The core method", [P(
        "Each run applies the same three steps: trust the input, collapse the event to one run, "
        "and deliver once per unique channel. The trace size follows directly from the graph.")])
    story.append(CodeBlock(
        "signature  = \"sha256=\" + hex(HMAC_SHA256(secret, raw_body))\n"
        "accept     = compare_digest(signature, X-Hub-Signature-256)\n"
        "\n"
        "mappings   = mappings where repo == lower(event.repo)      # all users\n"
        "workflow   = 1 per opened event                          # 3 LLM calls\n"
        "channels   = unique(m.channel_id for m in mappings), each with its workspace token\n"
        "\n"
        "trace steps per run = planner 2 + researcher 3 + action (2 + N) = 7 + N", W))
    story.append(Spacer(1, 5))
    story.append(P(
        "<b>Example.</b> Three mappings point at one repository: two at the same channel C1 and one at "
        "C2 in another workspace. One PR then produces 1 workflow, 3 LLM calls, 2 Slack posts "
        "and 7 + 2 = 9 trace steps. With secret <font name='Mono' size='8.4'>my-secret</font> and body "
        "<font name='Mono' size='8.4'>{\"action\":\"opened\"}</font>, the expected header begins "
        "<font name='Mono' size='8.4'>sha256=6e862694…</font>. Changing one byte of the body changes the "
        "digest, and the request is rejected."))

    # 6. What works today
    story += heading("6. What works today", [P(
        "No performance, cost or quality measurements were taken during the hackathon, and the "
        "repository has no automated tests. The table lists behaviour that is wired up end to end "
        "in the code. The backend compiles cleanly, the frontend builds, and a scripted test of the "
        "WebSocket endpoint confirmed that missing, invalid and non-owner tokens are rejected and that the "
        "owner receives events.")])
    story += [
        table([
            ["Capability", "Status", "Where"],
            ["Signed GitHub App intake for PRs and issues (17 actions)", "Working", "github_webhooks.py"],
            ["Three-agent LangGraph pipeline with per-agent fallbacks", "Working", "agents/"],
            ["Slack delivery across several workspaces, de-duplicated", "Working", "graphs/pipeline.py"],
            ["Outgoing webhooks: Discord embed, Slack block, signed JSON", "Working", "custom_webhooks.py"],
            ["Saved agent trace, reloadable for any past run", "Working", "trace.py"],
            ["Live trace over a JWT-authenticated WebSocket, 2 s polling fallback",
             "Working", "websocket.py, useWorkflowStream.ts"],
        ], [0.56 * W, 0.20 * W, 0.24 * W]),
        Spacer(1, 6),
    ]
    story += bullets([
        "<b>The full path runs without anyone stepping in:</b> a signed event leads to a stored workflow, "
        "three agents, Slack posts and webhook delivery, with no manual step after set-up.",
        "<b>Failures still produce a report:</b> if the model returns nothing usable, the code falls "
        "back to a report built from the PR fields.",
        "<b>Every run can be inspected:</b> each step (thinking, tool call, result) streams to the "
        "owner's dashboard as it happens and is stored as a database row, so a reload shows the same trace.",
        "<b>Multi-tenant delivery:</b> one event reaches every unique mapped channel with the "
        "correct workspace credentials.",
    ])
    story.append(P(
        "Caveat: these statements come from reading the code, manual use during the hackathon "
        "and a stubbed-database test of the socket, not end-to-end automated tests or measurements. Step durations are not yet recorded, so run times "
        "are not reported.", "note"))

    # 7. Tech stack
    story += heading("7. Tech stack", [table([
        ["Area", "Technology"],
        ["Backend", "Python 3.12, FastAPI, async SQLAlchemy, asyncpg"],
        ["Agents", "LangGraph StateGraph; OpenAI SDK via OpenRouter (gpt-oss-120b, free tier)"],
        ["Search", "Tavily (LangChain integration, 5 results per query)"],
        ["Data", "PostgreSQL (Neon)"],
        ["Integrations", "GitHub App + OAuth, Slack OAuth v2 and Bot API, outgoing webhooks"],
        ["Auth", "JWT (HS256, 72 h), bcrypt, GitHub OAuth"],
        ["Frontend", "React 19, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query"],
        ["Hosting", "Render (backend), Vercel (frontend)"],
    ], [0.22 * W, 0.78 * W])])

    # 8. Improve next
    story += heading("8. What I would improve next", bullets([
        "<b>Scale the live channel.</b> Share WebSocket broadcasts across backend instances through "
        "Redis pub/sub, and authenticate sockets with single-use tickets.",
        "<b>Durable job queue.</b> Move pipeline runs from in-process background tasks to a worker "
        "queue with retries, so the web process only accepts webhooks.",
        "<b>Research the actual change.</b> Give the Planner the PR's changed files and diff, not "
        "just its title and description.",
        "<b>Measure it.</b> Record step durations, token usage and delivery success, the first "
        "real numbers for latency and cost.",
        "<b>Encrypt stored credentials.</b> Encrypt Slack and GitHub tokens at rest.",
    ]))

    story.append(Spacer(1, 8))
    story.append(P(
        f"Live demo: <a href='{LIVE_URL}'><u>nexus-frontend-jet.vercel.app</u></a> "
        "(frontend on Vercel, backend on Render; available at the time of writing).", "note"))

    doc = BaseDocTemplate(
        str(out), pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=17 * mm, bottomMargin=22 * mm,
        title="Nexus: Project Write-up", author="Akshat Sipany",
        subject=SUBTITLE,
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=on_page)])
    doc.build(story)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", default=os.environ.get("NEXUS_FONT_DIR", str(HERE / "fonts")))
    ap.add_argument("--out", default=str(HERE / "Nexus-Writeup.pdf"))
    a = ap.parse_args()
    register_fonts(Path(a.fonts))
    ST.update(styles())
    build(Path(a.out))
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
