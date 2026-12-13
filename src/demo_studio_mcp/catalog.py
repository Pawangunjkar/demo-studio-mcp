"""
Scene type catalog and video recipes.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Every scene type with what it is for, the tool that adds it, its fields (read
from the models, so they never drift), and a ready example scene. Recipes are
importable storyboards for common kinds of video; their scenes need no media
files, and each recipe says where screenshots or recordings fit.
"""

from __future__ import annotations

import re
from typing import Any, get_args

from demo_studio_mcp.models import SLIDE_TYPES, Scene, SceneBase, SlideHeader

MANAGED = {
    "scene_id", "type", "narration_source", "audio_path", "transcript_path", "duration_sec", "word_timings", "status",
    "content_hash", "clip_path", "error", "line_starts", "line_durations",
}
COMMON = (
    "title*, narration_lines (one string per sentence) or narration_script, voice, voice_rate, voice_pitch, voice_volume, "
    "lead_sec, gap_sec, tail_sec, theme_override, transition_in, transition_sec, corner_logo"
)
SLIDE_COMMON = "subtitle, chapter (auto, a label, or \"\"), requested_duration_sec, backdrop"
ANCHORS = (
    'Anchors time animations to the narration: {"sentence": 2, "frac": 0.5} is halfway through the third sentence, '
    '{"time_sec": 4.2} is absolute, offset_sec nudges either. Without anchors, items follow the narration lines.'
)

LINES_3 = ["First sentence introduces the slide.", "Second sentence reveals the next item.", "Third sentence lands the point."]

SCENE_TYPES: dict[str, dict[str, Any]] = {
    "hero": {
        "tool": "demo_add_hero_scene", "group": "Openers and closers",
        "use": "Opening or closing card: kicker, two-line title with a gradient line, subtitle, chips, badge, optional video behind.",
        "tips": "align=left opens, align=center closes (footer = call to action). The project logo shows above the kicker.",
        "example": {
            "type": "hero", "title": "Acme Cloud", "title_line2": "Ship faster, together", "kicker": "ACME  ·  PRODUCT TOUR",
            "subtitle": "One platform for planning, building, and running software",
            "chips": [{"text": "Plan", "icon": "calendar"}, {"text": "Build", "icon": "code"}, {"text": "Run", "icon": "rocket"}],
            "narration_lines": ["Meet Acme Cloud.", "One platform for planning, building, and running software."],
        },
    },
    "title": {
        "tool": "demo_add_title_scene", "group": "Openers and closers",
        "use": "Simple title, section divider, or outro card with an optional badge and background image or video.",
        "tips": "style=section between chapters; layout center, left, or split.",
        "example": {"type": "title", "title": "Part 2: Getting started", "subtitle": "From sign-up to first deploy", "style": "section",
                    "narration_script": "Let's get you set up."},
    },
    "summary": {
        "tool": "demo_add_summary_slide", "group": "Openers and closers",
        "use": "Recap of 3-6 short bullet strings as a list or cards; also exports cleanly to PowerPoint.",
        "tips": "For icons, sub-lines, and per-sentence reveals use bullets instead.",
        "example": {"type": "summary", "title": "What we covered", "bullets": ["Connect your repo", "Configure a pipeline", "Deploy to production"],
                    "layout": "cards", "narration_script": "Connect, configure, deploy. That's all it takes."},
    },
    "bullets": {
        "tool": "demo_add_bullets_scene", "group": "Message slides",
        "use": "Key points revealed one per sentence: icon list, numbered steps, or a card grid, optionally beside a picture.",
        "tips": "style=numbered for steps, cards for 3-6 features; image_path adds a screenshot beside the list; dim_previous keeps focus.",
        "example": {
            "type": "bullets", "title": "Why teams switch", "style": "list", "dim_previous": True,
            "items": [{"text": "Faster delivery", "sub": "Ship in days, not months", "icon": "rocket"},
                      {"text": "Secure by default", "sub": "SSO, audit logs, and least privilege", "icon": "shield"},
                      {"text": "Lower cost", "sub": "Pay only for what you use", "icon": "trend-down"}],
            "narration_lines": ["Teams switch for three reasons.", "They deliver faster.", "They are secure by default.", "And they spend less."],
        },
    },
    "tiles": {
        "tool": "demo_add_tiles_scene", "group": "Message slides",
        "use": "A grid of 2-6 icon tiles; each lights up on its sentence while the others stay dimmed.",
        "tips": "Good for capabilities, pillars, or modules. columns forces the grid width.",
        "example": {
            "type": "tiles", "title": "Platform pillars",
            "tiles": [{"title": "Observe", "text": "Metrics, logs, and traces in one place", "icon": "eye"},
                      {"title": "Automate", "text": "Pipelines that fix themselves", "icon": "refresh"},
                      {"title": "Protect", "text": "Policies enforced on every change", "icon": "shield"}],
            "narration_lines": ["The platform stands on three pillars.", "Observe everything.", "Automate the busywork.", "Protect every change."],
        },
    },
    "compare": {
        "tool": "demo_add_compare_scene", "group": "Message slides",
        "use": "Side-by-side comparison of 2-3 columns (before/after, us vs them, plans) with rows revealed per sentence.",
        "tips": 'Cells are text or "yes"/"no"/"partial" (check, cross, half). highlight glows the winning column at the end.',
        "example": {
            "type": "compare", "title": "Before and after", "highlight": 1,
            "columns": [{"title": "Manual releases", "icon": "wrench"}, {"title": "With Acme", "icon": "rocket"}],
            "rows": [{"label": "Release time", "cells": ["2 weeks", "2 hours"]}, {"label": "Rollback", "cells": ["no", "yes"]},
                     {"label": "Audit trail", "cells": ["partial", "yes"]}],
            "narration_lines": ["Here is the difference.", "Releases drop from weeks to hours.", "Rollback is one click.", "And every change is audited."],
        },
    },
    "quote": {
        "tool": "demo_add_quote_scene", "group": "Message slides",
        "use": "Testimonial or key statement; words light up in reading order, with author, role, and an avatar or logo.",
        "tips": "emphasis lists phrases drawn in the accent gradient. Keep it under ~40 words.",
        "example": {"type": "quote", "title": "What customers say",
                    "quote": "We cut our release cycle from two weeks to two hours, and nobody misses the late nights.",
                    "author": "Dana Lee", "role": "VP Engineering, Globex", "emphasis": ["two weeks to two hours"],
                    "narration_script": "We cut our release cycle from two weeks to two hours, and nobody misses the late nights."},
    },
    "chart": {
        "tool": "demo_add_chart_scene", "group": "Data",
        "use": "Animated column, bar, line, or donut chart with count-up values, units, a highlighted point, and a caption.",
        "tips": "column/line for trends over time, bar for rankings, donut for shares (up to 8). unit_position=prefix for $.",
        "example": {
            "type": "chart", "title": "Weekly deployments", "kind": "column", "highlight": 3, "caption": "4x more deploys in a year",
            "points": [{"label": "Q1", "value": 120}, {"label": "Q2", "value": 210}, {"label": "Q3", "value": 340}, {"label": "Q4", "value": 480}],
            "narration_lines": ["Deployments grew every quarter.", "From 120 in Q1", "to 210, then 340,", "and 480 by Q4."],
        },
    },
    "process_kpi": {
        "tool": "demo_add_process_kpi_scene", "group": "Data",
        "use": "Up to 4 process steps with moving dots, then up to 3 big count-up KPI tiles.",
        "tips": "Steps only, stats only, or both. count_up animates numbers; blocks draws small labelled boxes.",
        "example": {
            "type": "process_kpi", "title": "How it pays off",
            "steps": [{"title": "Commit", "icon": "code"}, {"title": "Test", "icon": "check"}, {"title": "Deploy", "icon": "rocket"}],
            "stats": [{"value": "92%", "label": "fewer failed releases", "count_up": True},
                      {"value": "3.5x", "label": "faster lead time", "count_up": True}],
            "narration_lines": ["Every commit flows through test and deploy automatically.", "Failed releases drop by 92 percent.",
                                "And lead time is three and a half times faster."],
        },
    },
    "timeline": {
        "tool": "demo_add_timeline_scene", "group": "Data",
        "use": "Roadmap or history: 2-7 milestones above and below a line, a TODAY marker, and status pills.",
        "tips": "today is a position between milestones (e.g. 1.5); status text like DONE, BETA, PLANNED.",
        "example": {
            "type": "timeline", "title": "Roadmap", "today": 1.5,
            "milestones": [{"title": "Beta", "text": "50 design partners", "status": "DONE"},
                           {"title": "GA", "text": "Self-serve sign-up", "status": "DONE"},
                           {"title": "Enterprise", "text": "SSO and audit", "status": "IN PROGRESS"},
                           {"title": "Marketplace", "text": "Partner apps", "status": "PLANNED"}],
            "narration_lines": ["Here is where we are.", "Beta and GA are done.", "Enterprise features are in progress.", "The marketplace comes next."],
        },
    },
    "flow": {
        "tool": "demo_add_flow_diagram_scene", "group": "Explain how it works",
        "use": "Animated architecture or process diagram: nodes, groups, edges, travelling packets, guided camera, step captions.",
        "tips": "steps activate nodes, reveal edges, and send packets on anchors; layout left_to_right, top_to_bottom, radial, auto.",
        "example": {
            "type": "flow", "title": "How a request flows",
            "flow_spec": {
                "layout": "left_to_right",
                "nodes": [{"id": "user", "label": "User", "icon": "user"}, {"id": "api", "label": "API Gateway", "icon": "gateway"},
                          {"id": "svc", "label": "Orders Service", "icon": "server"}, {"id": "db", "label": "Database", "icon": "database"}],
                "edges": [{"id": "e1", "from": "user", "to": "api"}, {"id": "e2", "from": "api", "to": "svc"}, {"id": "e3", "from": "svc", "to": "db"}],
                "steps": [{"at": {"sentence": 0}, "activate": ["user", "api"], "reveal_edges": ["e1"], "send_packets": ["e1"]},
                          {"at": {"sentence": 1}, "activate": ["svc"], "reveal_edges": ["e2"], "send_packets": ["e2"]},
                          {"at": {"sentence": 2}, "activate": ["db"], "reveal_edges": ["e3"], "send_packets": ["e3"]}],
            },
            "narration_lines": ["A user request hits the API gateway.", "The gateway routes it to the orders service.", "Which reads and writes the database."],
        },
    },
    "story": {
        "tool": "demo_add_story_scene", "group": "Explain how it works",
        "use": "2-5 cards in a row with request/response lanes, dot bursts with counters, thinking dots, speech bubbles, and a banner.",
        "tips": ("Best for 'who talks to whom' stories (agent to system, client to service). steps focus cards and send bursts. "
                 "zoom = camera move into one card with a detail panel of up to 4 items beside it; by default it starts on the line before "
                 "the last len(items) lines and lights one item per line. out_at zooms back out; side picks the panel side."),
        "example": {
            "type": "story", "title": "An agent at work",
            "cards": [{"id": "user", "title": "Customer", "icon": "user"}, {"id": "agent", "title": "AI Agent", "icon": "brain"},
                      {"id": "crm", "title": "CRM", "icon": "database"}],
            "links": [{"id": "l1", "from": "user", "to": "agent"}, {"id": "l2", "from": "agent", "to": "crm"}],
            "bubbles": [{"id": "ask", "text": "Why is my bill higher?", "card": "user"}],
            "banner": [{"text": "Answered in 4 seconds", "icon": "bolt", "color": "success"}],
            "steps": [{"at": {"sentence": 0}, "focus": ["user"], "show": ["ask"], "send": [{"link": "l1"}]},
                      {"at": {"sentence": 1}, "focus": ["agent", "crm"], "thinking": "agent", "send": [{"link": "l2", "count": 3}]},
                      {"at": {"sentence": 2}, "focus": ["user"], "send": [{"link": "l1", "direction": "response"}], "show": ["banner"]}],
            "zoom": {"card": "agent", "tag": "INSIDE", "heading": "How the agent answers",
                     "items": [{"title": "Reads the bill", "text": "Charges, usage and plan changes", "icon": "doc"},
                               {"title": "Explains it", "text": "Plain words, with the exact amounts", "icon": "chat"}]},
            "narration_lines": ["A customer asks about a higher bill.", "The agent checks the CRM.", "And answers in seconds.",
                                "Here is what happens inside.", "It reads the bill and the usage.", "Then it explains the change in plain words."],
        },
    },
    "code": {
        "tool": "demo_add_code_scene", "group": "Explain how it works",
        "use": "Editor window: code types in with syntax highlighting, then lines are highlighted step by step with notes.",
        "tips": "At most 22 lines; language python, javascript, typescript, java, go, sql, bash, ... typing=false shows it at once.",
        "example": {
            "type": "code", "title": "Deploy from CI", "language": "python", "file_name": "deploy.py",
            "code": "from acme import Client\n\nclient = Client(token=TOKEN)\nrelease = client.deploy(\"orders\", version=\"1.4.2\")\nrelease.wait()\nprint(release.url)",
            "steps": [{"lines": [3], "note": "Authenticate once"}, {"lines": [4, 5], "note": "Deploy and wait for health checks"}],
            "narration_lines": ["Deploying from CI is a few lines.", "Create a client with your token.", "Then deploy a version and wait until it is healthy."],
        },
    },
    "screenshot": {
        "tool": "demo_add_screenshot_scene", "group": "Show the product",
        "use": "A screenshot with Ken Burns motion, zoom target, highlight boxes, and callouts, in an optional browser or macOS frame.",
        "tips": "Boxes are in screenshot pixels. Pair with narration that names what is highlighted.",
        "example": {"type": "screenshot", "title": "The dashboard", "image_path": "C:/media/dashboard.png", "window_frame": "browser",
                    "highlights": [{"x": 80, "y": 120, "w": 600, "h": 320}],
                    "narration_script": "The dashboard shows every service at a glance."},
    },
    "video_clip": {
        "tool": "demo_add_video_clip_scene", "group": "Show the product",
        "use": "A range of a screen recording or video, sped up or fitted to the narration, with zoom regions and optional original audio.",
        "tips": "speed_mode=fit stretches the range to the narration; zoom_regions punch in on details.",
        "example": {"type": "video_clip", "title": "Creating a project", "video_path": "C:/media/walkthrough.mp4", "start_sec": 12, "end_sec": 40,
                    "speed_mode": "fit", "narration_script": "Creating a project takes three clicks."},
    },
    "demo_split": {
        "tool": "demo_add_demo_split_scene", "group": "Show the product",
        "use": "Cropped recording segments in an app window beside key-message cards that light up per sentence; can freeze and zoom.",
        "tips": "One segment per sentence; crop in source pixels; focus zooms into a box on the last frame of a segment.",
        "example": {"type": "demo_split", "title": "Live in the app", "video_path": "C:/media/walkthrough.mp4",
                    "segments": [{"start_sec": 5, "end_sec": 15}, {"start_sec": 30, "end_sec": 42}],
                    "cards": [{"title": "Find the order", "icon": "search"}, {"title": "Refund in one click", "icon": "check"}],
                    "narration_lines": ["The agent finds the order.", "And refunds it in one click."]},
    },
    "multi_clip": {
        "tool": "demo_add_multi_clip_scene", "group": "Show the product",
        "use": "Several cropped pieces of a recording, one per sentence, crossfaded full frame.",
        "tips": "Use when a walkthrough needs several cuts but no cards.",
        "example": {"type": "multi_clip", "title": "Highlights", "video_path": "C:/media/walkthrough.mp4",
                    "segments": [{"start_sec": 3, "end_sec": 9}, {"start_sec": 20, "end_sec": 26}],
                    "narration_lines": ["Search is instant.", "And reports export with one click."]},
    },
    "web_recording": {
        "tool": "demo_record_web_clip", "group": "Show the product",
        "use": "Records a live website with scripted actions (goto, click, fill, press, scroll, hover, wait) in headless Chromium.",
        "tips": "The tool records immediately and adds the scene; use stable CSS selectors.",
        "example": {"type": "web_recording", "title": "Signing up", "url": "https://example.com",
                    "actions": [{"type": "wait", "ms": 1000}, {"type": "scroll", "dy": 600}],
                    "narration_script": "Signing up takes seconds."},
    },
}

GROUPS = ("Openers and closers", "Message slides", "Data", "Explain how it works", "Show the product")


def _scene(type_: str, **fields: Any) -> dict[str, Any]:
    return {"type": type_, **fields}


RECIPES: dict[str, dict[str, Any]] = {
    "product_demo": {
        "title": "Product demo", "length": "60-120 s",
        "use": "Show what a product does and why it matters: problem, how it works, the product in action, results.",
        "settings": {"theme": "saas-dark", "narration_mode": "lines", "transition": {"type": "fade", "duration_sec": 0.5}},
        "media": "After the flow scene, add the product in action: demo_add_demo_split_scene or demo_add_video_clip_scene "
                 "(screen recording), demo_record_web_clip (live site), or demo_add_screenshot_scene.",
        "scenes": [
            _scene("hero", title="Acme Cloud", title_line2="Ship faster, together", kicker="ACME  ·  PRODUCT TOUR",
                   chips=[{"text": "Plan"}, {"text": "Build"}, {"text": "Run"}],
                   narration_lines=["Meet Acme Cloud.", "One place to plan, build, and run your software."]),
            _scene("bullets", title="The problem", style="list", dim_previous=True,
                   items=[{"text": "Releases take weeks", "icon": "clock"}, {"text": "Tools don't talk to each other", "icon": "puzzle"},
                          {"text": "Nobody sees the whole picture", "icon": "eye"}],
                   narration_lines=["Most teams hit the same walls.", "Releases take weeks.", "Tools don't talk to each other.",
                                    "And nobody sees the whole picture."]),
            SCENE_TYPES["flow"]["example"] | {"title": "How it works"},
            SCENE_TYPES["compare"]["example"],
            SCENE_TYPES["process_kpi"]["example"] | {"title": "Results"},
            _scene("hero", title="Start free today", align="center", footer="acme.example/start",
                   badge={"text": "NO CREDIT CARD", "icon": "check", "color": "success"}, transition_in="fadeblack",
                   narration_lines=["Start free today at acme dot example."]),
        ],
    },
    "exec_update": {
        "title": "Executive update", "length": "60-90 s",
        "use": "Quarterly or program update for leadership: headline KPIs, trend, roadmap, and the ask.",
        "settings": {"theme": "executive-light", "narration_mode": "lines", "transition": {"type": "fade", "duration_sec": 0.6}},
        "media": "Optional: a demo_split scene to show a shipped feature live.",
        "scenes": [
            _scene("hero", title="Q3 Platform Update", title_line2="On track for GA", kicker="ENGINEERING  ·  Q3 REVIEW",
                   narration_lines=["Here is the Q3 platform update.", "We are on track for GA."]),
            _scene("process_kpi", title="Headline numbers",
                   stats=[{"value": "99.95%", "label": "uptime", "count_up": True}, {"value": "42", "label": "enterprise customers", "count_up": True},
                          {"value": "-31%", "label": "cloud cost per user", "count_up": True}],
                   narration_lines=["Three numbers stand out.", "Uptime held at ninety-nine point nine five percent.",
                                    "We now serve forty-two enterprise customers.", "And cost per user is down thirty-one percent."]),
            SCENE_TYPES["chart"]["example"] | {"title": "Adoption trend", "kind": "line"},
            SCENE_TYPES["timeline"]["example"],
            _scene("bullets", title="What we need", style="numbered",
                   items=[{"text": "Two more SRE hires", "sub": "To keep on-call sustainable"},
                          {"text": "Budget for the EU region", "sub": "Unblocks three enterprise deals"}],
                   narration_lines=["Two asks.", "Two more SRE hires.", "And budget for the EU region."]),
            _scene("hero", title="Thank you", align="center", footer="Questions?", narration_lines=["Thank you. Happy to take questions."]),
        ],
    },
    "tutorial": {
        "title": "Tutorial or how-to", "length": "90-180 s",
        "use": "Teach a task step by step: what you will learn, numbered steps with code, a recap.",
        "settings": {"theme": "github-dark", "narration_mode": "lines", "transition": {"type": "slideleft", "duration_sec": 0.5}},
        "media": "Between the code steps, add demo_add_screenshot_scene or demo_add_video_clip_scene to show the result on screen.",
        "scenes": [
            _scene("title", title="Deploy your first service", subtitle="A 2-minute tutorial", style="intro",
                   narration_script="In two minutes you'll deploy your first service."),
            _scene("bullets", title="What you'll learn", style="numbered",
                   items=[{"text": "Install the CLI"}, {"text": "Write a deploy script"}, {"text": "Ship and verify"}],
                   narration_lines=["Here's the plan.", "Install the CLI.", "Write a short deploy script.", "Then ship it and verify."]),
            _scene("code", title="Step 1: install", language="bash", typing=True,
                   code="pip install acme-cli\nacme login\nacme init orders",
                   steps=[{"lines": [2], "note": "Opens the browser to sign in"}],
                   narration_lines=["Install the CLI with pip.", "Log in once, and initialise your service."]),
            SCENE_TYPES["code"]["example"] | {"title": "Step 2: deploy"},
            _scene("summary", title="Recap", bullets=["Install and log in", "Deploy with three lines", "Watch it go live"], layout="cards",
                   narration_script="Install, deploy, and watch it go live. You're done."),
        ],
    },
    "launch": {
        "title": "Feature or product launch", "length": "45-90 s",
        "use": "Announce something new with energy: hero, what's new, proof, availability, call to action.",
        "settings": {"theme": "mood-energetic-dark", "narration_mode": "lines", "transition": {"type": "zoomin", "duration_sec": 0.6}},
        "media": "Use a background_path video on the opening hero, and a demo_split scene to show the feature live.",
        "scenes": [
            _scene("hero", title="Introducing", title_line2="Acme Copilot", kicker="NEW  ·  AVAILABLE TODAY",
                   subtitle="Your AI teammate for every release", narration_lines=["Introducing Acme Copilot.", "Your AI teammate for every release."]),
            SCENE_TYPES["tiles"]["example"] | {"title": "What's new"},
            SCENE_TYPES["quote"]["example"],
            _scene("chart", title="Hours saved per week", kind="bar", unit="h", highlight=0, caption="Measured across 50 beta teams",
                   points=[{"label": "Platform", "value": 12}, {"label": "Payments", "value": 9}, {"label": "Mobile", "value": 7},
                           {"label": "Data", "value": 5}],
                   narration_lines=["Beta teams saved real time.", "Platform teams saved twelve hours a week.", "Payments, nine.",
                                    "Mobile, seven.", "And data teams, five."]),
            _scene("hero", title="Try it today", align="center", footer="acme.example/copilot", transition_in="circleopen",
                   badge={"text": "FREE FOR 30 DAYS", "icon": "star", "color": "accent"}, narration_lines=["Try Copilot free for thirty days."]),
        ],
    },
    "explainer": {
        "title": "Concept explainer", "length": "60-120 s",
        "use": "Explain how something works (an architecture, a process, an AI agent) with diagrams rather than screens.",
        "settings": {"theme": "midnight-aurora", "narration_mode": "lines", "transition": {"type": "dissolve", "duration_sec": 0.6}},
        "media": "Optional: a screenshot scene to ground the concept in the real product.",
        "scenes": [
            _scene("hero", title="How AI agents", title_line2="talk to your systems", kicker="EXPLAINER",
                   narration_lines=["How do AI agents talk to your systems?", "Let's walk through it."]),
            SCENE_TYPES["story"]["example"],
            SCENE_TYPES["flow"]["example"] | {"title": "Under the hood"},
            _scene("bullets", title="Why it's safe", style="cards",
                   items=[{"text": "Read-only by default", "icon": "lock"}, {"text": "Every call is logged", "icon": "doc"},
                          {"text": "Humans approve changes", "icon": "user"}],
                   narration_lines=["Three guardrails keep it safe.", "Agents are read-only by default.", "Every call is logged.",
                                    "And humans approve any change."]),
            _scene("hero", title="That's the idea", align="center", footer="Learn more at acme.example", narration_lines=["That's the whole idea."]),
        ],
    },
    "data_report": {
        "title": "Data report", "length": "60-120 s",
        "use": "Walk through numbers: trend, breakdown, comparison, and the takeaways.",
        "settings": {"theme": "corporate", "narration_mode": "lines", "transition": {"type": "fade", "duration_sec": 0.5}},
        "media": "Usually none; add a screenshot of the source dashboard if it helps credibility.",
        "scenes": [
            _scene("title", title="Customer Support Report", subtitle="October 2026", narration_script="Here is the October support report."),
            _scene("chart", title="Tickets per week", kind="line",
                   points=[{"label": "W1", "value": 820}, {"label": "W2", "value": 760}, {"label": "W3", "value": 640}, {"label": "W4", "value": 590}],
                   caption="Down 28% in four weeks", narration_lines=["Ticket volume fell every week.", "From 820", "to 760, then 640,", "and 590 in week four."]),
            _scene("chart", title="Where tickets come from", kind="donut", unit="%",
                   points=[{"label": "Billing", "value": 46}, {"label": "Login", "value": 27}, {"label": "Orders", "value": 18}, {"label": "Other", "value": 9}],
                   highlight=0, narration_lines=["Billing drives almost half of all tickets.", "Login issues are next.", "Then orders.", "Everything else is small."]),
            _scene("compare", title="Self-service vs agents", columns=[{"title": "Self-service"}, {"title": "Agents"}],
                   rows=[{"label": "Median resolution", "cells": ["3 min", "4 h"]}, {"label": "Cost per ticket", "cells": ["$0.40", "$6.10"]}],
                   highlight=0, narration_lines=["Self-service wins on both counts.", "Minutes instead of hours.", "And a fraction of the cost."]),
            _scene("bullets", title="Takeaways", style="numbered",
                   items=[{"text": "Fix the top three billing questions"}, {"text": "Promote self-service on login"}],
                   narration_lines=["Two takeaways.", "Fix the top billing questions.", "And promote self-service for login."]),
        ],
    },
    "release_notes": {
        "title": "Release notes", "length": "45-90 s",
        "use": "What changed in a release: highlights, an API change, old vs new, and deprecations.",
        "settings": {"theme": "github-dark", "narration_mode": "lines", "transition": {"type": "smoothleft", "duration_sec": 0.5}},
        "media": "Add a short video_clip per headline feature if you have recordings.",
        "scenes": [
            _scene("hero", title="Release 4.2", title_line2="What's new", kicker="RELEASE NOTES",
                   narration_lines=["Release four point two is out.", "Here's what's new."]),
            SCENE_TYPES["tiles"]["example"] | {"title": "Highlights"},
            _scene("code", title="API change", language="javascript", file_name="client.js",
                   code="// before\nclient.deploy(service, { wait: true })\n\n// after\nawait client.deployments.create({ service, wait: true })",
                   steps=[{"lines": [5], "note": "Promise-based, typed options"}],
                   narration_lines=["One API changed.", "Deploys now go through the deployments resource and return a promise."]),
            _scene("timeline", title="Deprecations",
                   milestones=[{"title": "4.2", "text": "Old deploy() warns", "status": "NOW"}, {"title": "4.4", "text": "Opt-in removal"},
                               {"title": "5.0", "text": "deploy() removed", "status": "PLANNED"}], today=0,
                   narration_lines=["The old call keeps working for now.", "It warns from four point two.", "And is removed in five point oh."]),
        ],
    },
    "case_study": {
        "title": "Customer case study", "length": "60-120 s",
        "use": "A customer story: the challenge, the solution, the results, and their words.",
        "settings": {"theme": "ocean", "narration_mode": "lines", "transition": {"type": "fade", "duration_sec": 0.6}},
        "media": "Add customer-provided footage as a hero background_path or a video_clip.",
        "scenes": [
            _scene("hero", title="Globex", title_line2="2 weeks to 2 hours", kicker="CUSTOMER STORY",
                   narration_lines=["This is how Globex went from two-week releases to two hours."]),
            _scene("bullets", title="The challenge", style="list",
                   items=[{"text": "300 engineers, one release train", "icon": "users"}, {"text": "Every release needed a war room", "icon": "flag"}],
                   narration_lines=["Globex had a scaling problem.", "Three hundred engineers shared one release train.", "And every release needed a war room."]),
            SCENE_TYPES["flow"]["example"] | {"title": "The solution"},
            SCENE_TYPES["process_kpi"]["example"] | {"title": "The results"},
            SCENE_TYPES["quote"]["example"],
            _scene("hero", title="Your turn", align="center", footer="acme.example/customers", narration_lines=["Your team could be next."]),
        ],
    },
}

BUILTIN_RECIPES: frozenset[str] = frozenset(RECIPES.keys())
_RECIPE_NAME_RE = __import__("re").compile(r"^[a-z0-9][a-z0-9_-]*$")


def register_recipes(recipes: dict[str, dict[str, Any]]) -> list[str]:
    """Validate and add plugin recipes to RECIPES in place, refusing name clashes."""
    if not isinstance(recipes, dict):
        raise ValueError("add_recipes expects a dict mapping recipe name to recipe specification")
    staged: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    for raw_name, spec in recipes.items():
        key = str(raw_name or "").strip().lower().replace("-", "_")
        if not key or not _RECIPE_NAME_RE.match(key):
            raise ValueError(f"invalid recipe name {raw_name!r}")
        if key in BUILTIN_RECIPES or key in RECIPES or key in seen:
            raise ValueError(f"recipe {key!r} clashes with an existing recipe")
        if not isinstance(spec, dict):
            raise ValueError(f"recipe {key!r} must be a dict")
        if not spec.get("title") or not isinstance(spec.get("scenes"), list) or not spec["scenes"]:
            raise ValueError(f"recipe {key!r} requires a non-empty 'title' and 'scenes' list")
        normalized = {
            "title": str(spec["title"]),
            "length": str(spec.get("length") or "60-90 s"),
            "use": str(spec.get("use") or ""),
            "settings": dict(spec.get("settings") or {}),
            "media": str(spec.get("media") or "Renders without extra media; add screenshots or clips as needed."),
            "scenes": list(spec["scenes"]),
        }
        staged.append((key, normalized))
        seen.add(key)
    for key, normalized in staged:
        RECIPES[key] = normalized
    return [key for key, _ in staged]


def unregister_recipes(names: list[str]) -> None:
    """Remove plugin-registered recipes (for tests)."""
    for raw_name in names:
        key = str(raw_name or "").strip().lower().replace("-", "_")
        if key not in BUILTIN_RECIPES:
            RECIPES.pop(key, None)


def scene_classes() -> dict[str, type]:
    union = get_args(Scene)[0]
    return {cls.model_fields["type"].default: cls for cls in get_args(union)}


def scene_fields(scene_type: str) -> list[str]:
    """Fields of one scene type beyond the common ones: name* when required, name=default for simple defaults."""
    cls = scene_classes()[scene_type]
    skip = MANAGED | set(SceneBase.model_fields) | (set(SlideHeader.model_fields) | {"backdrop"} if scene_type in SLIDE_TYPES else set())
    out = []
    for name, field in cls.model_fields.items():
        if name in skip:
            continue
        key = field.alias or name
        default = field.default
        if field.is_required():
            out.append(f"{key}*")
        elif default is True:
            out.append(f"{key}=true")
        elif isinstance(default, (str, int, float)) and not isinstance(default, bool) and default != "":
            out.append(f"{key}={default}")
        else:
            out.append(key)
    return out


def recipe_storyboard(name: str) -> dict[str, Any]:
    recipe = RECIPES[name]
    return {"storyboard_version": 1, "name": recipe["title"], "settings": recipe["settings"], "scenes": recipe["scenes"]}
