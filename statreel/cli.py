"""statreel CLI.

  statreel scenes                                 list simulations + what they converge to
  statreel themes                                 list visual engines
  statreel generate --kind galton                 no JSON needed: stock copy, real run
  statreel generate --kind buffon --params needles=8000,length=0.6
  statreel generate --scene scene.json --theme neon --seed 7
  statreel demo                                   render every example scene
  statreel record out/reel.html                   reel → MP4 (needs playwright)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import __version__
from .render import write_reel
from .scene import (auto_scene, load_scene, param_help, parse_params,
                    resolve_params)
from .sim import SCENE_INFO, SCENES
from .spec import build_spec, new_seed, spec_summary
from .themes import THEMES

PLAYWRIGHT_VENV = Path("/home/username/code_projects/repos/image_gen_v1/.venv/bin/python")
EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def _parse_seed(s):
    if s is None or s == "auto":
        return None
    return int(s, 0) & 0xFFFFFFFF


def _theme_arg(s):
    if s in (None, "auto"):
        return None
    if s not in THEMES:
        sys.exit(f"unknown theme {s!r} — have: {', '.join(THEMES)}")
    return s


def _render(scene, out_dir, seed=None, theme=None, name=None, music=True, quiet=False):
    seed = new_seed() if seed is None else seed
    try:
        spec = build_spec(scene, seed=seed, theme=theme, music=music)
    except ValueError as e:
        sys.exit(f"✗ {e}")
    name = name or f"{spec['scene']}-{spec['theme']}-{seed}"
    out = write_reel(spec, out_dir, name)
    if not quiet:
        print(f"✓ {out['html']}")
        print(f"  {spec_summary(spec)}")
    return out, spec


def cmd_generate(args):
    if bool(args.scene) == bool(args.kind):
        sys.exit("give exactly one of --scene FILE or --kind NAME "
                 f"(kinds: {', '.join(SCENES)})")
    if args.kind:
        if args.kind not in SCENES:
            sys.exit(f"unknown scene {args.kind!r} — have: {', '.join(SCENES)}")
        try:
            params = parse_params(args.params, args.kind)
        except ValueError as e:
            sys.exit(f"✗ {e}\n  {args.kind}: {param_help(args.kind)}")
        scene = auto_scene(args.kind, params)
    else:
        try:
            scene = load_scene(args.scene)
        except ValueError as e:
            sys.exit(f"✗ {e}")
        if args.params:
            try:
                extra = parse_params(args.params, scene["scene"])
            except ValueError as e:
                sys.exit(f"✗ {e}\n  {scene['scene']}: {param_help(scene['scene'])}")
            scene = {**scene, "params": {**(scene.get("params") or {}), **extra}}

    out, _spec = _render(scene, args.out, seed=_parse_seed(args.seed),
                         theme=_theme_arg(args.theme), name=args.name,
                         music=not args.no_music)
    print("  view:   open in a browser (tap to play)")
    print(f"  record: statreel record {out['html']}")


def cmd_demo(args):
    scenes_dir = Path(args.scenes) if args.scenes else EXAMPLES_DIR
    files = sorted(scenes_dir.glob("*.json"))
    if not files:
        sys.exit(f"no example scenes in {scenes_dir}/")
    base = _parse_seed(args.seed)
    base = new_seed() if base is None else base
    themes = list(THEMES)
    for i, path in enumerate(files):
        try:
            scene = load_scene(path)
        except ValueError as e:
            sys.exit(f"✗ {e}")
        _render(scene, args.out, seed=(base + i * 7919) & 0xFFFFFFFF,
                theme=_theme_arg(args.theme) or themes[i % len(themes)],
                music=not args.no_music)


def cmd_all(args):
    """One reel per simulation, straight from the built-in copy."""
    base = _parse_seed(args.seed)
    base = new_seed() if base is None else base
    themes = list(THEMES)
    for i, kind in enumerate(SCENES):
        _render(auto_scene(kind), args.out, seed=(base + i * 7919) & 0xFFFFFFFF,
                theme=_theme_arg(args.theme) or themes[i % len(themes)],
                music=not args.no_music)


def cmd_scenes(_args):
    for kind in SCENES:
        blurb, truth = SCENE_INFO[kind]
        print(f"{kind}")
        print(f"  {blurb}")
        print(f"  converges to: {truth}")
        print(f"  params: {param_help(kind)}")


def cmd_themes(_args):
    for name, th in THEMES.items():
        print(f"{name:12s} {th['label']:16s} — {th['tagline']}")


def _record(argv):
    try:
        import playwright  # noqa: F401
        from . import record
        record.main(argv)
        return
    except ImportError:
        pass
    if PLAYWRIGHT_VENV.exists():
        script = Path(__file__).parent / "record.py"
        r = subprocess.run([str(PLAYWRIGHT_VENV), str(script), *argv])
        if r.returncode != 0:
            sys.exit(r.returncode)
        return
    sys.exit("✗ playwright not available — install it, or run under a venv that has it")


def cmd_record(args):
    _record(args.rest)


def cmd_params(args):
    kind = args.kind
    if kind not in SCENES:
        sys.exit(f"unknown scene {kind!r} — have: {', '.join(SCENES)}")
    print(f"{kind}: {param_help(kind)}")
    print(f"  defaults resolve to: {resolve_params(kind, {})}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="statreel", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"statreel {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="scene (file or --kind) → self-contained HTML reel")
    g.add_argument("--scene", help="scene JSON file")
    g.add_argument("--kind", help=f"built-in scene: {' | '.join(SCENES)}")
    g.add_argument("--params", help="key=value,key=value overrides (see `statreel params KIND`)")
    g.add_argument("--theme", default="auto", help=f"auto | {' | '.join(THEMES)}")
    g.add_argument("--seed", default="auto", help="'auto' or an integer (hex ok)")
    g.add_argument("--no-music", action="store_true")
    g.add_argument("--out", default="out")
    g.add_argument("--name", help="output base name (default scene-theme-seed)")
    g.set_defaults(fn=cmd_generate)

    d = sub.add_parser("demo", help="render every example scene")
    d.add_argument("--scenes", help=f"scenes dir (default {EXAMPLES_DIR})")
    d.add_argument("--theme", default="auto", help="force one theme (default: cycle)")
    d.add_argument("--seed", default="auto")
    d.add_argument("--no-music", action="store_true")
    d.add_argument("--out", default="out/demo")
    d.set_defaults(fn=cmd_demo)

    a = sub.add_parser("all", help="one reel per simulation, using the built-in copy")
    a.add_argument("--theme", default="auto")
    a.add_argument("--seed", default="auto")
    a.add_argument("--no-music", action="store_true")
    a.add_argument("--out", default="out/all")
    a.set_defaults(fn=cmd_all)

    sub.add_parser("scenes", help="list simulations and what they converge to").set_defaults(fn=cmd_scenes)
    sub.add_parser("themes", help="list visual engines").set_defaults(fn=cmd_themes)

    pp = sub.add_parser("params", help="show one scene's parameters and defaults")
    pp.add_argument("kind")
    pp.set_defaults(fn=cmd_params)

    rec = sub.add_parser("record", help="reel HTML → MP4 (see record.py --help)")
    rec.add_argument("rest", nargs=argparse.REMAINDER)
    rec.set_defaults(fn=cmd_record)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
