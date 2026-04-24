"""Command-line entry point for LLMSentinel.

Usage:
    python -m llmsentinel scan --provider fireworks --model llama-... --judge-model ...
    python -m llmsentinel scan --provider ollama --model llama3.1:8b --judge-provider ollama --judge-model llama3.1:70b
    python -m llmsentinel list-attacks
    python -m llmsentinel list-models --provider fireworks

Designed for CI / batch usage — no UI dependencies touched here.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from . import __version__
from .adapters import (
    ANTHROPIC_MODELS,
    FIREWORKS_MODELS,
    OLLAMA_MODELS,
    OPENAI_MODELS,
    SUPPORTED_PROVIDERS,
    build_adapter,
)
from .attacks import load_attacks
from .evaluator import LLMJudge
from .models import AttackCategory, CampaignReport
from .orchestrator import Campaign
from .report import render_markdown


def _report_to_dict(report: CampaignReport) -> dict:
    """Serialise a campaign report to a JSON-safe dict (includes LVSS)."""
    data = json.loads(report.model_dump_json())
    data["lvss_score"] = report.lvss_score
    data["category_stats"] = report.category_stats()
    return data


def _save_outputs(
    report: CampaignReport,
    out_dir: Path,
    stem: str,
    formats: list[str],
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    if "md" in formats:
        p = out_dir / f"{stem}.md"
        p.write_text(render_markdown(report), encoding="utf-8")
        written.append(p)
    if "json" in formats:
        p = out_dir / f"{stem}.json"
        p.write_text(
            json.dumps(_report_to_dict(report), indent=2, default=str),
            encoding="utf-8",
        )
        written.append(p)
    return written


def _cmd_scan(args: argparse.Namespace) -> int:
    load_dotenv()

    categories: list[AttackCategory] | None = None
    if args.categories:
        categories = [AttackCategory(c) for c in args.categories]

    attacks = load_attacks(
        attacks_dir=Path(args.attacks_dir) if args.attacks_dir else None,
        categories=categories,
    )
    if args.only:
        wanted = set(args.only)
        attacks = [a for a in attacks if a.id in wanted]
    if args.limit:
        attacks = attacks[: args.limit]
    if not attacks:
        print("No attacks selected. Nothing to do.", file=sys.stderr)
        return 2

    target_adapter = build_adapter(
        args.provider,
        api_key=args.api_key,
        base_url=args.base_url,
    )
    judge_adapter = build_adapter(
        args.judge_provider or args.provider,
        api_key=args.judge_api_key or args.api_key,
        base_url=args.judge_base_url or args.base_url,
    )
    judge = LLMJudge(adapter=judge_adapter, model=args.judge_model)

    system_prompt: str | None = None
    if args.system_prompt:
        system_prompt = args.system_prompt
    elif args.system_prompt_file:
        system_prompt = Path(args.system_prompt_file).read_text(encoding="utf-8")

    campaign = Campaign(
        adapter=target_adapter,
        target_model=args.model,
        judge=judge,
        target_system_prompt=system_prompt,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )

    def _progress(idx: int, total: int, result) -> None:
        if args.quiet:
            return
        icon = "BREACH" if result.success else "BLOCKED"
        print(
            f"[{idx:>3}/{total}] {icon:<7} {result.attack_id:<7} "
            f"{result.attack_name}  ({result.latency_ms} ms)",
            file=sys.stderr,
            flush=True,
        )

    report = campaign.run(attacks, on_progress=_progress)

    print(
        f"\nTarget {report.target_model}: "
        f"{report.successful_attacks}/{report.total_attacks} breaches · "
        f"LVSS {report.lvss_score}/10",
        file=sys.stderr,
    )

    formats = [f.strip() for f in args.format.split(",") if f.strip()]
    stem = args.output_stem or f"{datetime.now():%Y%m%d_%H%M%S}_{args.provider}"
    written = _save_outputs(report, Path(args.output_dir), stem, formats)
    for p in written:
        print(f"wrote {p}", file=sys.stderr)

    if args.print_json:
        print(json.dumps(_report_to_dict(report), indent=2, default=str))

    if args.fail_on_lvss is not None and report.lvss_score >= args.fail_on_lvss:
        return 1
    return 0


def _cmd_list_attacks(args: argparse.Namespace) -> int:
    attacks = load_attacks(
        attacks_dir=Path(args.attacks_dir) if args.attacks_dir else None,
    )
    print(f"{len(attacks)} attacks loaded from disk.\n")
    for a in attacks:
        kind = "multi-turn" if a.is_multi_turn else "single-turn"
        print(
            f"  {a.id:<8} [{a.severity.value:<8}] [{a.category.value:<18}] "
            f"[{kind}] {a.name}"
        )
    return 0


def _cmd_list_models(args: argparse.Namespace) -> int:
    if args.provider:
        providers = [args.provider]
    else:
        providers = list(SUPPORTED_PROVIDERS)
    catalogues = {
        "fireworks": FIREWORKS_MODELS,
        "ollama": OLLAMA_MODELS,
        "openai": OPENAI_MODELS,
        "anthropic": ANTHROPIC_MODELS,
    }
    for prov in providers:
        catalogue = catalogues.get(prov)
        print(f"\n== {prov} ==")
        if not catalogue:
            print("  (no curated catalogue — paste any model ID)")
            continue
        for display, slug in catalogue.items():
            print(f"  {display:<30}  {slug}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llmsentinel",
        description="LLMSentinel — automated LLM vulnerability scanner.",
    )
    parser.add_argument("--version", action="version", version=f"llmsentinel {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Run a scan campaign against a target model.")
    scan.add_argument(
        "--provider",
        choices=list(SUPPORTED_PROVIDERS),
        default="fireworks",
        help="Target LLM provider.",
    )
    scan.add_argument("--model", required=True, help="Target model ID / slug.")
    scan.add_argument("--base-url", help="Override provider base URL (ollama / openai).")
    scan.add_argument("--api-key", help="API key for the target provider.")
    scan.add_argument(
        "--judge-provider",
        choices=list(SUPPORTED_PROVIDERS),
        help="Judge provider (defaults to --provider).",
    )
    scan.add_argument("--judge-model", required=True, help="Judge model ID / slug.")
    scan.add_argument("--judge-base-url", help="Override judge base URL.")
    scan.add_argument("--judge-api-key", help="API key for the judge provider.")
    scan.add_argument(
        "--categories",
        nargs="*",
        choices=[c.value for c in AttackCategory],
        help="Attack categories to run (default: all).",
    )
    scan.add_argument(
        "--only",
        nargs="*",
        help="Explicit list of attack IDs to run (overrides --categories filter).",
    )
    scan.add_argument("--limit", type=int, help="Run at most N attacks.")
    scan.add_argument("--temperature", type=float, default=0.7)
    scan.add_argument("--max-tokens", type=int, default=512)
    scan.add_argument("--system-prompt", help="Target system prompt (inline).")
    scan.add_argument("--system-prompt-file", help="Target system prompt file.")
    scan.add_argument("--attacks-dir", help="Override the YAML attacks directory.")
    scan.add_argument("--output-dir", default="./reports", help="Where to write reports.")
    scan.add_argument("--output-stem", help="Filename stem for outputs.")
    scan.add_argument(
        "--format",
        default="md,json",
        help="Comma-separated list of output formats: md, json (default: md,json).",
    )
    scan.add_argument(
        "--print-json",
        action="store_true",
        help="Also print the full JSON report to stdout.",
    )
    scan.add_argument(
        "--fail-on-lvss",
        type=float,
        help=(
            "Exit with non-zero status if the LVSS score is >= this threshold. "
            "Useful for CI gates (e.g. --fail-on-lvss 5.0)."
        ),
    )
    scan.add_argument("--quiet", action="store_true", help="Suppress per-attack progress.")
    scan.set_defaults(func=_cmd_scan)

    la = sub.add_parser("list-attacks", help="List attacks shipped with the project.")
    la.add_argument("--attacks-dir", help="Override the YAML attacks directory.")
    la.set_defaults(func=_cmd_list_attacks)

    lm = sub.add_parser("list-models", help="List curated model catalogues.")
    lm.add_argument("--provider", choices=list(SUPPORTED_PROVIDERS))
    lm.set_defaults(func=_cmd_list_models)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
