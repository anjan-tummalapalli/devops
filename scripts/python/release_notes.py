#!/usr/bin/env python3
"""Generate a detailed PDF release-notes report between two git tags.

Usage:
    python3 scripts/release_notes.py <current-tag>
        [--latest-tag <tag>] [--output report.pdf]

If --latest-tag is omitted, the most recent tag reachable from <current-tag>
(other than itself) is used. Charts are rendered with matplotlib and embedded
in the PDF via reportlab.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import struct
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

CATEGORIES = [
    ("feat", "Features"),
    ("fix", "Bug Fixes"),
    ("perf", "Performance Improvements"),
    ("refactor", "Refactoring"),
    ("docs", "Documentation"),
    ("test", "Tests"),
    ("build", "Build & Dependencies"),
    ("ci", "CI / Tooling"),
    ("chore", "Chores & Maintenance"),
]
CATEGORY_ORDER = [name for _, name in CATEGORIES] + ["Other"]
LARGE_COMMIT_FILES = 50


@dataclass
class Commit:
    sha: str
    short_sha: str
    author: str
    date: datetime
    subject: str
    body: str
    files: list[str] = field(default_factory=list)

    @property
    def category(self) -> str:
        for prefix, name in CATEGORIES:
            if self.subject.lower().startswith(
                prefix + "("
            ) or self.subject.lower().startswith(prefix + ":"):
                return name
        if self.subject.lower().startswith(
            (
                "feat",
                "fix",
                "perf",
                "refactor",
                "docs",
                "test",
                "build",
                "ci",
                "chore",
            )
        ):
            head = self.subject.split(":", 1)[0].split("(", 1)[0].lower()
            for prefix, name in CATEGORIES:
                if head == prefix:
                    return name
        return "Other"

    @property
    def breaking(self) -> bool:
        return (
            "!" in self.subject.split(":", 1)[0]
            or "BREAKING CHANGE" in self.body
        )


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def resolve_tags(
    repo: Path, current: str, latest: str | None
) -> tuple[str, str]:
    run_git(repo, "rev-parse", "--verify", f"{current}^{{commit}}")
    if latest is None:
        tags = [
            t
            for t in run_git(
                repo, "tag", "--merged", current, "--sort=-creatordate"
            ).splitlines()
            if t != current
        ]
        if not tags:
            sys.exit(
                f"No earlier tag found for {current!r}; "
                "pass --latest-tag explicitly "
                "(e.g. the previous release tag or a commit-ish)."
            )
        latest = tags[0]
    run_git(repo, "rev-parse", "--verify", f"{latest}^{{commit}}")
    return latest, current


def parse_commits(repo: Path, latest: str, current: str) -> list[Commit]:
    fmt = "%H%x1f%an%x1f%aI%x1f%s%x1f%b%x1e"
    raw = run_git(
        repo,
        "log",
        "--reverse",
        f"{latest}..{current}",
        f"--pretty=format:{fmt}",
    )
    commits = []
    for record in raw.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, author, date, subject, body = record.split("\x1f", 4)
        commits.append(
            Commit(
                sha=sha.strip(),
                short_sha=sha.strip()[:8],
                author=author.strip(),
                date=datetime.fromisoformat(date.strip()),
                subject=subject.strip(),
                body=body.strip(),
            )
        )
    # File lists per commit (name-only, appended after a NUL-ish separator).
    names = run_git(
        repo,
        "log",
        "--reverse",
        f"{latest}..{current}",
        "--name-only",
        "--pretty=format:%x00%H",
    )
    by_sha: dict[str, list[str]] = {}
    current_sha = None
    for line in names.splitlines():
        if line.startswith("\x00"):
            current_sha = line[1:].strip()
            by_sha[current_sha] = []
        elif line.strip() and current_sha:
            by_sha[current_sha].append(line.strip())
    for c in commits:
        c.files = by_sha.get(c.sha, [])
    return commits


def module_of(path: str) -> str:
    parts = path.split("/")
    if len(parts) > 1 and parts[0] in {
        "assessment-module",
        "ebaa",
        "portal",
        "platform",
        "framework-service",
        "contracts",
        "packages",
        "infra",
        "e2e",
    }:
        return (
            "/".join(parts[:2])
            if parts[0] in {"ebaa", "portal", "platform", "packages"}
            else parts[0]
        )
    return parts[0] if parts else "(root)"


def make_charts(commits: list[Commit], out_dir: Path) -> dict[str, Path]:
    charts: dict[str, Path] = {}

    # Commits per day
    days = Counter(c.date.date() for c in commits)
    if days:
        xs = sorted(days)
        fig, ax = plt.subplots(figsize=(7, 2.6))
        ax.plot(xs, [days[d] for d in xs], marker="o", color="#2b6cb0")
        ax.fill_between(xs, [days[d] for d in xs], alpha=0.15, color="#2b6cb0")
        ax.set_title("Commits per day", fontsize=11)
        ax.set_ylabel("commits")
        fig.autofmt_xdate()
        fig.tight_layout()
        p = out_dir / "commits_per_day.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["commits_per_day"] = p

    # Commits by category
    cats = Counter(c.category for c in commits)
    if cats:
        fig, ax = plt.subplots(figsize=(4.2, 3.4))
        labels = [k for k, _ in cats.most_common()]
        ax.barh(labels[::-1], [cats[k] for k in labels[::-1]], color="#4a5568")
        ax.set_title("Commits by category", fontsize=11)
        fig.tight_layout()
        p = out_dir / "by_category.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["by_category"] = p

    # Top contributors
    authors = Counter(c.author for c in commits)
    if authors:
        top = authors.most_common(10)
        fig, ax = plt.subplots(figsize=(4.6, 3.4))
        ax.barh(
            [a for a, _ in top][::-1],
            [n for _, n in top][::-1],
            color="#d69e2e",
        )
        ax.set_title("Commits per contributor", fontsize=11)
        fig.tight_layout()
        p = out_dir / "contributors.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["contributors"] = p

    # Top touched modules
    modules = Counter(module_of(f) for c in commits for f in c.files)
    if modules:
        top = modules.most_common(10)
        fig, ax = plt.subplots(figsize=(4.6, 3.4))
        ax.barh(
            [m for m, _ in top][::-1],
            [n for _, n in top][::-1],
            color="#38a169",
        )
        ax.set_title("Most-changed areas", fontsize=11)
        fig.tight_layout()
        p = out_dir / "top_modules.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["top_modules"] = p

    # Commits by weekday
    weekdays = Counter(c.date.weekday() for c in commits)
    if weekdays:
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        ax.bar(
            range(7),
            [weekdays.get(d, 0) for d in range(7)],
            color="#805ad5",
        )
        ax.set_xticks(range(7), names)
        ax.set_title("Commits by weekday", fontsize=11)
        ax.set_ylabel("commits")
        fig.tight_layout()
        p = out_dir / "by_weekday.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["by_weekday"] = p

    # Commits by hour of day
    hours = Counter(c.date.hour for c in commits)
    if hours:
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        ax.bar(range(24), [hours.get(h, 0) for h in range(24)], color="#319795")
        ax.set_xticks(range(0, 24, 3))
        ax.set_title("Commits by hour of day", fontsize=11)
        ax.set_xlabel("hour")
        ax.set_ylabel("commits")
        fig.tight_layout()
        p = out_dir / "by_hour.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["by_hour"] = p

    # Commit size distribution (files changed per commit)
    sizes = [len(c.files) for c in commits]
    if sizes:
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        ax.hist(sizes, bins=12, color="#dd6b20", edgecolor="white")
        ax.set_title("Files changed per commit", fontsize=11)
        ax.set_xlabel("files changed")
        ax.set_ylabel("commits")
        fig.tight_layout()
        p = out_dir / "commit_size.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["commit_size"] = p

    # File types touched
    exts = Counter(
        Path(f).suffix.lower() or "(none)" for c in commits for f in c.files
    )
    if exts:
        top = exts.most_common(8)
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        ax.barh(
            [e for e, _ in top][::-1],
            [n for _, n in top][::-1],
            color="#3182ce",
        )
        ax.set_title("File types touched", fontsize=11)
        fig.tight_layout()
        p = out_dir / "file_types.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        charts["file_types"] = p

    return charts


def recommendations(commits: list[Commit]) -> list[str]:
    recs: list[str] = []
    total = len(commits) or 1
    by_cat = Counter(c.category for c in commits)
    fixes = by_cat.get("Bug Fixes", 0)
    feats = by_cat.get("Features", 0)

    if fixes / total > 0.3:
        recs.append(
            f"High defect ratio: {fixes}/{total} commits are bug fixes "
            f"({fixes / total:.0%}). Consider a stabilization sprint "
            "and root-cause "
            "analysis before adding more features."
        )
    if feats == 0 and total > 5:
        recs.append(
            "No feature commits in this range; verify scope or tagging window."
        )
    non_conventional = [c for c in commits if c.category == "Other"]
    if non_conventional:
        recs.append(
            f"{len(non_conventional)} commit(s) do not follow "
            "Conventional Commits "
            "(e.g. "
            + ", ".join(f"`{c.short_sha}`" for c in non_conventional[:5])
            + "). Adopting the convention improves changelog automation."
        )
    large = [c for c in commits if len(c.files) > LARGE_COMMIT_FILES]
    if large:
        recs.append(
            f"{len(large)} commit(s) touch more than "
            f"{LARGE_COMMIT_FILES} files "
            "(e.g. "
            + ", ".join(f"`{c.short_sha}`" for c in large[:5])
            + "); prefer smaller, reviewable changes."
        )
    todos = [
        line.strip()
        for c in commits
        for line in (c.subject + "\n" + c.body).splitlines()
        if "TODO" in line or "FIXME" in line or "HACK" in line
    ]
    if todos:
        recs.append(
            f"{len(todos)} TODO/FIXME/HACK marker(s) mentioned "
            "in commit messages; "
            "track them in the issue backlog so they are not lost."
        )
    churn = Counter(module_of(f) for c in commits for f in c.files)
    if churn:
        top_area, top_count = churn.most_common(1)[0]
        recs.append(
            f"Highest churn area: `{top_area}` ({top_count} file touches). "
            "Prioritize regression coverage and review attention there."
        )
    breaking = [c for c in commits if c.breaking]
    if breaking:
        recs.append(
            f"{len(breaking)} breaking change(s) detected ("
            + ", ".join(f"`{c.short_sha}`" for c in breaking[:5])
            + "); ensure migration notes and consumer communication."
        )
    if not recs:
        recs.append("No improvement signals detected; release looks healthy.")
    return recs


def build_pdf(
    commits: list[Commit],
    latest: str,
    current: str,
    charts: dict[str, Path],
    output: Path,
) -> None:
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=22, spaceAfter=6)
    h2 = ParagraphStyle(
        "h2",
        parent=styles["Heading2"],
        fontSize=14,
        spaceBefore=14,
        spaceAfter=6,
    )
    body = ParagraphStyle(
        "body", parent=styles["BodyText"], fontSize=9.5, leading=13
    )
    small = ParagraphStyle(
        "small", parent=body, fontSize=8, textColor=colors.grey
    )
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11)

    doc = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
    )
    story = []

    dates = [c.date for c in commits]
    if dates:
        span = f"{min(dates):%Y-%m-%d} → {max(dates):%Y-%m-%d}"
    else:
        span = "n/a"
    story.append(Paragraph(f"Release Notes — {current}", h1))
    story.append(
        Paragraph(
            f"Comparing <b>{latest}</b> → <b>{current}</b> · "
            f"{len(commits)} commits · "
            f"{len({c.author for c in commits})} contributors · {span}",
            body,
        )
    )
    story.append(Spacer(1, 6))

    # Summary table
    by_cat = Counter(c.category for c in commits)
    by_author = Counter(c.author for c in commits)
    rows = [["Category", "Commits"]] + [
        [k, str(by_cat.get(k, 0))] for k in CATEGORY_ORDER
    ]
    t = Table(rows, colWidths=[120, 60])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2d3748")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
                ("FONTSIZE", (0, 1), (-1, -1), 9),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 6))

    # Release statistics
    commit_dates = [c.date.date() for c in commits]
    if commit_dates:
        first, last = min(commit_dates), max(commit_dates)
        working_days = 0
        d = first
        while d <= last:
            if d.weekday() < 5:
                working_days += 1
            d += timedelta(days=1)
        total_days = (last - first).days + 1
        commit_days = len(set(commit_dates))
        total_files = sum(len(c.files) for c in commits)
        unique_files = len({f for c in commits for f in c.files})
        stats_rows = [
            ["Working days (Mon–Fri)", str(working_days)],
            ["Calendar days", str(total_days)],
            ["Days with commits", str(commit_days)],
            ["Committers", str(len(by_author))],
            ["Commits", str(len(commits))],
            [
                "Avg commits / working day",
                f"{len(commits) / max(working_days, 1):.1f}",
            ],
            ["File touches", f"{total_files} ({unique_files} unique)"],
            ["Avg files / commit", f"{total_files / max(len(commits), 1):.1f}"],
            ["Breaking changes", str(sum(1 for c in commits if c.breaking))],
        ]
    else:
        stats_rows = []
    if stats_rows:
        st = Table([["Metric", "Value"]] + stats_rows, colWidths=[95, 55])
        st.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2f855a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                    ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
                    ("FONTSIZE", (0, 1), (-1, -1), 9),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f0fff4")],
                    ),
                ]
            )
        )
        story.append(Paragraph("Release Statistics", styles["Heading3"]))
        story.append(st)

    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "Top contributors: "
            + ", ".join(f"{a} ({n})" for a, n in by_author.most_common(8)),
            small,
        )
    )

    def chart(key: str, width_mm: float = 90) -> Image | None:
        path = charts.get(key)
        if path is None:
            return None
        with open(path, "rb") as fh:
            fh.seek(16)
            w, h = struct.unpack(">II", fh.read(8))
        img = Image(
            str(path), width=width_mm * mm, height=width_mm * mm * h / w
        )
        img.hAlign = "CENTER"
        return img

    # Overview charts: activity timeline and category breakdown side by side
    overview = [
        img for img in (chart("commits_per_day"), chart("by_category")) if img
    ]
    if overview:
        row = overview + [Spacer(1, 1)] * (2 - len(overview))
        ct = Table([row], colWidths=[95 * mm] * 2)
        ct.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(Spacer(1, 8))
        story.append(ct)

    # Contributor chart next to the contributor summary
    img = chart("contributors")
    if img:
        story.append(Spacer(1, 6))
        story.append(img)

    # Activity analytics: weekday, hour-of-day and commit-size charts
    analytics = [
        img
        for img in (
            chart("by_weekday"),
            chart("by_hour"),
            chart("commit_size"),
            chart("file_types"),
        )
        if img
    ]
    if analytics:
        story.append(PageBreak())
        story.append(Paragraph("Activity Analytics", h2))
        for i in range(0, len(analytics), 2):
            row = analytics[i : i + 2]
            row += [Spacer(1, 1)] * (2 - len(row))
            at = Table([row], colWidths=[95 * mm] * 2)
            at.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(at)
            story.append(Spacer(1, 10))

    # Commit details by category
    story.append(PageBreak())
    story.append(Paragraph("Commit Details", h2))
    for cat in CATEGORY_ORDER:
        group = [c for c in commits if c.category == cat]
        if not group:
            continue
        story.append(Paragraph(f"{cat} ({len(group)})", styles["Heading3"]))
        rows = []
        for c in group:
            flag = " ⚠ breaking" if c.breaking else ""
            subj = (
                c.subject.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            rows.append(
                [
                    Paragraph(
                        f"<font face='Courier'>{c.short_sha}</font>", cell
                    ),
                    Paragraph(c.author, cell),
                    Paragraph(
                        f"{c.date:%Y-%m-%d} · {len(c.files)} files", cell
                    ),
                    Paragraph(subj + flag, cell),
                ]
            )
        tt = Table(
            rows, colWidths=[20 * mm, 32 * mm, 30 * mm, 88 * mm], repeatRows=0
        )
        tt.setStyle(
            TableStyle(
                [
                    (
                        "GRID",
                        (0, 0),
                        (-1, -1),
                        0.25,
                        colors.HexColor("#cbd5e0"),
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    (
                        "ROWBACKGROUNDS",
                        (0, 0),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f7fafc")],
                    ),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(tt)
        story.append(Spacer(1, 8))

    # Recommendations
    story.append(PageBreak())
    story.append(Paragraph("Improvements Needed", h2))
    img = chart("top_modules")
    if img:
        story.append(
            Paragraph("Most-changed areas (churn hotspots)", styles["Heading3"])
        )
        story.append(img)
        story.append(Spacer(1, 8))
    for i, rec in enumerate(recommendations(commits), 1):
        story.append(Paragraph(f"{i}. {rec}", body))
        story.append(Spacer(1, 4))

    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            f"Generated {datetime.now():%Y-%m-%d %H:%M} "
            "by scripts/release_notes.py",
            ParagraphStyle("foot", parent=small, alignment=1),
        )
    )
    doc.build(story)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "current_tag", help="tag at the head of the release (e.g. v1.2.0)"
    )
    ap.add_argument(
        "--latest-tag",
        help="previous tag to compare against (default: nearest earlier tag)",
    )
    ap.add_argument(
        "--repo", default=".", help="path to the git repository (default: cwd)"
    )
    ap.add_argument(
        "--output", help="output PDF path (default: release-notes-<tag>.pdf)"
    )
    ap.add_argument(
        "--fetch",
        action="store_true",
        help="run `git fetch --tags --prune` first so remote tags are current",
    )
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    if args.fetch:
        run_git(repo, "fetch", "--tags", "--prune")
    latest, current = resolve_tags(repo, args.current_tag, args.latest_tag)
    commits = parse_commits(repo, latest, current)
    if not commits:
        sys.exit(f"No commits between {latest} and {current}.")

    output = Path(args.output or f"release-notes-{current}.pdf").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        charts = make_charts(commits, Path(tmp))
        build_pdf(commits, latest, current, charts, output)
    print(f"Wrote {output} ({len(commits)} commits, {latest}..{current})")


if __name__ == "__main__":
    main()
