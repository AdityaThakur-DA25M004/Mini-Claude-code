"""CLI for the GitHub PR review bot.

Usage:
    python -m github_integration.pr_bot_cli owner/repo 42
    python -m github_integration.pr_bot_cli owner/repo 42 --suggest-patches
    python -m github_integration.pr_bot_cli owner/repo 42 --post-comment
"""

from __future__ import annotations

import argparse

from github_integration.pr_reviewer import PullRequestReviewer


def main() -> None:
    parser = argparse.ArgumentParser(description="Review a GitHub PR.")
    parser.add_argument("repo", help="owner/repo")
    parser.add_argument("pull_number", type=int)
    parser.add_argument("--max-files", type=int, default=25)
    parser.add_argument("--suggest-patches", action="store_true")
    parser.add_argument(
        "--post-comment",
        action="store_true",
        help="Post the review as a PR comment (requires a write-scoped token).",
    )
    args = parser.parse_args()

    reviewer = PullRequestReviewer()
    result = reviewer.review(
        args.repo,
        args.pull_number,
        max_files=args.max_files,
        suggest_patches=args.suggest_patches,
        post_comment=args.post_comment,
    )
    print(result.body)
    print(f"\nFiles reviewed: {result.files_reviewed}  ·  Avg score: {result.avg_score}/10")
    if result.comment_url:
        print(f"Comment posted: {result.comment_url}")


if __name__ == "__main__":
    main()
