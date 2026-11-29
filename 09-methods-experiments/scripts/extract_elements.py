#!/usr/bin/env python3
"""Extract methods/experiments elements from provided materials only.

Produces an inventory of steps, settings, parameters, datasets, controls,
and reproducibility items, plus conflicts and material gaps. Never invents
values that are not present in the files.
"""
from __future__ import annotations

import argparse
import ast
import configparser
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    discover_files,
    is_probably_text,
    line_number,
    load_json,
    looks_secret_key,
    read_text,
    redact,
    rel_to,
    snippet,
    write_json,
    write_text,
)

# Categories used for coverage checks (six official element classes).
CATEGORIES = ("step", "setting", "parameter", "dataset", "control", "reproducibility")

# Runtime artifacts and case wrappers are not experimental materials.
SKIP_EXTRACT_NAMES = {
    "case.json", "task.md", "case_summary.json", "file_manifest.json",
    "result.json", "result.draft.json", "element_inventory.json", "conflicts.json",
    "alignment_report.json", "alignment_report.md", "source_map.json", "source_map.md",
    "parameter_table.md", "parameter_table.json", "metrics.json",
    "changelog.md", "review_flags.md", "gaps_and_questions.md",
    "reproducibility_checklist.md", "methods_chapter.md", "methods_chapter.scaffold.md",
}
MANUSCRIPT_NAME_RE = re.compile(
    r"(draft|manuscript|chapter|paper|改稿|旧稿)", re.I
)
OBSERVATION_LEAVES = {
    "accuracy", "acc", "macro_f1", "micro_f1", "f1", "f1_score", "loss",
    "val_loss", "train_loss", "bleu", "rouge", "auc", "mse", "rmse", "mae",
    "epochs_observed", "epoch_mentioned",
}

SETTING_KEYS = {
    "seed", "random_seed", "randomseed", "rng_seed", "torch_seed", "numpy_seed",
    "device", "gpu", "gpus", "cuda", "hardware", "cpu", "num_workers",
    "precision", "amp", "dtype", "mixed_precision",
    "python", "python_version", "torch", "tensorflow", "cuda_version",
    "os", "platform", "hostname", "env", "environment",
    "repeats", "repeat", "n_runs", "num_runs", "runs", "n_repeat",
    "n_replicates", "replicates", "n_trials", "trial",
    "epoch", "epochs", "max_epochs", "steps", "max_steps",
    "batch_size", "eval_batch_size", "val_batch_size",
}
PARAM_HINTS = {
    "lr", "learning_rate", "weight_decay", "dropout", "momentum", "beta1", "beta2",
    "warmup", "patience", "threshold", "temperature", "temp", "ph", "pH",
    "concentration", "rpm", "wavelength", "voltage", "current", "pressure",
    "flow_rate", "volume", "mass", "time", "duration", "window", "hidden_size",
    "hidden_dim", "num_layers", "n_layers", "vocab_size", "ngram", "n_gram",
    "max_len", "max_length", "embedding_dim", "optimizer", "scheduler",
    "loss", "criterion", "activation", "kernel", "c", "C", "gamma", "alpha",
    "lambda", "l1", "l2", "clip", "grad_clip", "label_smoothing",
}
DATASET_KEYS = {
    "dataset", "data", "data_path", "data_dir", "datadir", "corpus",
    "train_path", "val_path", "valid_path", "test_path", "split", "splits",
    "train_ratio", "val_ratio", "valid_ratio", "test_ratio",
    "n_train", "n_val", "n_test", "num_samples", "sample_size",
    "preprocess", "preprocessing", "tokenizer", "version", "revision",
}
CONTROL_KEYS = {
    "baseline", "baselines", "ablation", "ablations", "control", "controls",
    "comparator", "reference_model", "reference_method",
}
REPRO_KEYS = {
    "command", "cmd", "entrypoint", "script", "commit", "git", "git_commit",
    "sha", "revision", "tag", "checkpoint", "ckpt", "requirements",
    "environment_yml", "docker", "image", "license", "url", "download",
}
STEP_LINE_RE = re.compile(
    r"^\s*(?:(?:step\s*)?\d+[\.\)、]|\(?\d+\)|[-*]|第[一二三四五六七八九十0-9]+[步阶段节])\s+\S",
    re.I,
)
KV_RE = re.compile(
    r"(?P<key>[A-Za-z_][A-Za-z0-9_.\-/]*)\s*(?:=|:)\s*(?P<val>"
    r"[+-]?(?:\d+(?:\.\d+)?)(?:\s*[/:]\s*\d+(?:\.\d+)?){1,6}|"
    r"v?\d+(?:\.\d+)+[\w.-]*|"
    r"\d+\-\d+|"
    r"[+-]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+-]?\d+)?%?|"
    r"\"[^\"]{0,200}\"|'[^']{0,200}'|"
    r"[A-Za-z][A-Za-z0-9_./+-]{0,80})"
)
UNIT_RE = re.compile(
    r"(?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*"
    r"(?P<unit>°C|℃|K|kPa|MPa|Pa|mL|ml|µL|uL|μL|L|mg|g|kg|mM|μM|uM|nM|M|"
    r"rpm|min|mins|minutes|h|hr|hrs|hours|s|sec|secs|Hz|kHz|mm|µm|um|nm|"
    r"%|epochs?|steps?|fold|x)\b"
)
COMMAND_RE = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)?(?:\$\s*)?(?:python(?:3)?|torchrun|poetry|pip|bash|sh|sbatch|"
    r"mpirun|accelerate|jupyter|Rscript|matlab)\b.*",
    re.I,
)
EPOCH_RE = re.compile(r"\b(?:epoch|epochs)\s*[:=]?\s*(\d+)(?:\s*/\s*(\d+))?", re.I)
EARLY_STOP_RE = re.compile(r"early\s*stopp(?:ed|ing)\b(?:[^\n]{0,40}?epoch\s*(\d+))?", re.I)

# Integers often used as list markers or generic counts; still recorded but
# alignment treats them as low-priority when unsourced.
COMMON_SMALL_INTS = {str(i) for i in range(0, 11)}


def parse_simple_yaml(text: str) -> Any:
    """Minimal indented YAML subset. Used when PyYAML is unavailable."""
    lines = []
    for raw in text.splitlines():
        if (not raw.strip()) or raw.lstrip().startswith("#"):
            continue
        if raw.strip() == "---":
            continue
        lines.append(raw.rstrip())

    def parse_scalar(s: str) -> Any:
        s = s.strip()
        if s == "" or s in {"null", "Null", "NULL", "~"}:
            return None
        if s in {"true", "True", "TRUE", "yes"}:
            return True
        if s in {"false", "False", "FALSE", "no"}:
            return False
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            return s[1:-1]
        if s.startswith("[") and s.endswith("]"):
            inner = s[1:-1].strip()
            if not inner:
                return []
            return [parse_scalar(p) for p in inner.split(",")]
        try:
            if s.startswith("0") and s not in {"0", "0.0"} and not s.startswith("0.") and "e" not in s.lower():
                return s
            if any(c in s for c in ".eE"):
                return float(s)
            return int(s)
        except ValueError:
            return s

    def indent_of(line: str) -> int:
        return len(line) - len(line.lstrip(" "))

    def parse_block(idx: int, parent_indent: int) -> tuple[Any, int]:
        items: list[Any] = []
        mapping: dict[str, Any] = {}
        mode = None  # "list" or "map"
        while idx < len(lines):
            line = lines[idx]
            ind = indent_of(line)
            if ind < parent_indent:
                break
            if ind > parent_indent and mode is not None:
                break
            stripped = line.strip()
            if stripped.startswith("- "):
                if mode == "map" and not mapping:
                    pass
                mode = "list"
                rest = stripped[2:].strip()
                idx += 1
                if rest and ":" in rest and not rest.startswith(("{", "[")):
                    key, _, val = rest.partition(":")
                    child_indent = ind + 2
                    # maybe nested after this line
                    if val.strip() == "" and idx < len(lines) and indent_of(lines[idx]) > ind:
                        child, idx = parse_block(idx, indent_of(lines[idx]))
                        items.append({key.strip(): child})
                    else:
                        node: dict[str, Any] = {key.strip(): parse_scalar(val)}
                        if idx < len(lines) and indent_of(lines[idx]) > ind:
                            extra, idx = parse_block(idx, indent_of(lines[idx]))
                            if isinstance(extra, dict):
                                node.update(extra)
                        items.append(node)
                elif rest == "" or rest.endswith(":"):
                    if idx < len(lines) and indent_of(lines[idx]) > ind:
                        child, idx = parse_block(idx, indent_of(lines[idx]))
                        items.append(child)
                    else:
                        items.append(parse_scalar(rest[:-1] if rest.endswith(":") else rest))
                else:
                    items.append(parse_scalar(rest))
            else:
                mode = "map"
                if ":" not in stripped:
                    break
                key, _, val = stripped.partition(":")
                key = key.strip()
                val = val.strip()
                idx += 1
                if val == "" and idx < len(lines) and indent_of(lines[idx]) > ind:
                    child, idx = parse_block(idx, indent_of(lines[idx]))
                    mapping[key] = child
                else:
                    mapping[key] = parse_scalar(val)
        if mode == "list":
            return items, idx
        return mapping, idx

    if not lines:
        return {}
    base = indent_of(lines[0])
    obj, _ = parse_block(0, base)
    return obj


def load_yaml_text(text: str) -> tuple[Any, str]:
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text), "pyyaml"
    except Exception:
        try:
            return parse_simple_yaml(text), "simple-yaml"
        except Exception as exc:  # noqa: BLE001
            return None, f"yaml-parse-failed:{exc}"


def load_toml_text(text: str) -> tuple[Any, str]:
    try:
        import tomllib

        return tomllib.loads(text), "tomllib"
    except Exception as exc:  # noqa: BLE001
        return None, f"toml-parse-failed:{exc}"


def flatten(obj: Any, prefix: str = "") -> list[tuple[str, Any]]:
    rows: list[tuple[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            rows.extend(flatten(v, key))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            key = f"{prefix}[{i}]" if prefix else f"[{i}]"
            if isinstance(v, (dict, list)):
                rows.extend(flatten(v, key))
            else:
                rows.append((key, v))
    else:
        if prefix:
            rows.append((prefix, obj))
    return rows


def classify_key(name: str) -> str:
    low = name.lower()
    leaf = name.split(".")[-1]
    leaf = re.sub(r"\[\d+\]", "", leaf).strip().lower()
    compact = leaf.replace("-", "_")
    if "baseline" in low or "ablation" in low or compact in CONTROL_KEYS or compact.endswith("_baseline"):
        return "control"
    if compact in DATASET_KEYS or compact.startswith("dataset") or "split" in compact or low.startswith("dataset"):
        return "dataset"
    if compact in REPRO_KEYS or compact in {"git_hash", "commit_hash"} or low.startswith("dependency"):
        return "reproducibility"
    if compact in SETTING_KEYS or compact.endswith("_seed") or compact.endswith("_device"):
        return "setting"
    if compact in PARAM_HINTS or "learning_rate" in compact or compact.endswith("_rate"):
        return "parameter"
    if compact in {"name", "model", "method", "architecture", "optimizer"}:
        return "setting"
    return "parameter"


def value_to_str(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value != value:  # NaN
            return "nan"
        text = format(value, ".12g")
        return text
    return str(value)


def try_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.strip().rstrip("%")
        try:
            return float(s)
        except ValueError:
            return None
    return None


class Inventory:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.warnings: list[str] = []
        self.files_read: list[dict[str, Any]] = []
        self.files_skipped: list[dict[str, Any]] = []
        self._n = 0

    def add(
        self,
        category: str,
        name: str,
        value: Any,
        source_path: str,
        line: int,
        snippet_text: str,
        unit: str | None = None,
        applies_to: str = "",
        extra: dict[str, Any] | None = None,
    ) -> None:
        if looks_secret_key(name):
            value = redact(value)
            self.warnings.append(f"redacted possible secret field: {name} in {source_path}")
        self._n += 1
        item = {
            "id": f"E{self._n:03d}",
            "category": category if category in CATEGORIES else "parameter",
            "name": name,
            "value": value_to_str(value),
            "value_num": try_number(value),
            "unit": unit,
            "applies_to": applies_to,
            "source": {
                "path": source_path,
                "line": line,
                "snippet": snippet_text[:240],
            },
            "confidence": "extracted",
        }
        if extra:
            item.update(extra)
        self.items.append(item)


def add_flat_pairs(inv: Inventory, pairs: list[tuple[str, Any]], path: str, text: str, default_cat: str | None = None) -> None:
    # Line lookup: find first occurrence of the leaf key in the file text.
    for key, value in pairs:
        if value is None or value == "":
            continue
        if isinstance(value, (dict, list)):
            continue
        leaf = key.split(".")[-1]
        loc = text.find(leaf.split("[")[0])
        line = line_number(text, loc) if loc >= 0 else 1
        snip = snippet(text, loc, loc + 120) if loc >= 0 else f"{key}: {value_to_str(value)}"
        cat = default_cat or classify_key(key)
        unit = None
        if isinstance(value, str):
            m = UNIT_RE.search(value)
            if m and m.group("num") and value_to_str(value).startswith(m.group("num")):
                unit = m.group("unit")
        inv.add(cat, key, value, path, line, snip, unit=unit)


def extract_structured(inv: Inventory, path: Path, text: str, rel: str) -> None:
    suffix = path.suffix.lower()
    obj: Any = None
    if suffix == ".json" or path.name.endswith(".json"):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as exc:
            inv.warnings.append(f"{rel}: JSON parse failed ({exc}); falling back to line patterns")
            extract_kv_lines(inv, text, rel)
            return
    elif suffix in {".yaml", ".yml"}:
        obj, how = load_yaml_text(text)
        if obj is None:
            inv.warnings.append(f"{rel}: YAML parse failed ({how}); falling back to line patterns")
            extract_kv_lines(inv, text, rel)
            return
        if how == "simple-yaml":
            inv.warnings.append(f"{rel}: parsed with a limited YAML subset (PyYAML not used)")
    elif suffix == ".toml":
        obj, how = load_toml_text(text)
        if obj is None:
            inv.warnings.append(f"{rel}: TOML parse failed ({how}); falling back to line patterns")
            extract_kv_lines(inv, text, rel)
            return
    elif suffix in {".ini", ".cfg", ".conf"}:
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(text)
            obj = {s: dict(parser[s]) for s in parser.sections()}
            if parser.defaults():
                obj["DEFAULT"] = dict(parser.defaults())
        except configparser.Error as exc:
            inv.warnings.append(f"{rel}: INI parse failed ({exc}); falling back to line patterns")
            extract_kv_lines(inv, text, rel)
            return
    if obj is not None:
        add_flat_pairs(inv, flatten(obj), rel, text)


def extract_requirements(inv: Inventory, text: str, rel: str) -> None:
    for i, line in enumerate(text.splitlines(), 1):
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        m = re.match(r"([A-Za-z0-9_.\-]+)\s*([=~<>!]+)\s*([^\s;]+)", raw)
        if m:
            inv.add(
                "reproducibility",
                f"dependency.{m.group(1)}",
                f"{m.group(1)}{m.group(2)}{m.group(3)}",
                rel,
                i,
                raw,
                applies_to="software environment",
            )
        else:
            inv.add("reproducibility", f"dependency.{raw.split('[')[0]}", raw, rel, i, raw, applies_to="software environment")


def extract_python(inv: Inventory, text: str, rel: str) -> None:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        inv.warnings.append(f"{rel}: Python AST parse failed ({exc}); falling back to line patterns")
        extract_kv_lines(inv, text, rel)
        return

    def is_const(node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return True
        if isinstance(node, (ast.List, ast.Tuple)):
            return all(is_const(x) for x in node.elts)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)) and isinstance(node.operand, ast.Constant):
            return True
        return False

    def const_val(node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant):
            v = node.operand.value
            if isinstance(node.op, ast.USub) and isinstance(v, (int, float)):
                return -v
            return v
        if isinstance(node, (ast.List, ast.Tuple)):
            return [const_val(x) for x in node.elts]
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and is_const(node.value):
                name = node.targets[0].id
                if name.startswith("_"):
                    continue
                val = const_val(node.value)
                inv.add(classify_key(name), name, val, rel, getattr(node, "lineno", 1), f"{name} = {value_to_str(val)}")
            elif len(node.targets) == 1 and isinstance(node.value, ast.Dict):
                keys = node.value.keys
                vals = node.value.values
                for k, v in zip(keys, vals):
                    if isinstance(k, ast.Constant) and is_const(v):
                        key = str(k.value)
                        val = const_val(v)
                        prefix = ""
                        if isinstance(node.targets[0], ast.Name):
                            prefix = node.targets[0].id + "."
                        inv.add(classify_key(key), prefix + key, val, rel, getattr(node, "lineno", 1), f"{prefix}{key}: {value_to_str(val)}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
            # argparse defaults
            argname = None
            default = ast.Ellipsis
            if node.args and isinstance(node.args[0], ast.Constant):
                argname = str(node.args[0].value).lstrip("-").replace("-", "_")
            for kw in node.keywords:
                if kw.arg == "default" and is_const(kw.value):
                    default = const_val(kw.value)
                if kw.arg == "dest" and isinstance(kw.value, ast.Constant):
                    argname = str(kw.value.value)
            if argname and default is not ast.Ellipsis:
                inv.add(classify_key(argname), f"argparse.{argname}", default, rel, getattr(node, "lineno", 1), f"add_argument {argname} default={value_to_str(default)}")
    extract_kv_lines(inv, text, rel, only_if_new=True)


def extract_kv_lines(inv: Inventory, text: str, rel: str, only_if_new: bool = False) -> None:
    existing = {(it["name"], it["value"]) for it in inv.items if it["source"]["path"] == rel}
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        if COMMAND_RE.match(stripped):
            key = "command"
            if only_if_new and (key, stripped.lstrip("$ ").strip()) in existing:
                continue
            cmd = re.sub(r"^\[[^\]]+\]\s*", "", stripped).lstrip("$ ").strip()
            inv.add("reproducibility", "command", cmd, rel, i, stripped, applies_to="run command")
            continue
        if STEP_LINE_RE.match(stripped) and len(stripped) > 4:
            step_text = re.sub(r"^\s*(?:(?:step\s*)?\d+[\.\)、]|\(?\d+\)|[-*]|第[一二三四五六七八九十0-9]+[步阶段节])\s*", "", stripped, flags=re.I)
            name = f"step:{i}"
            if only_if_new and (name, step_text) in existing:
                continue
            inv.add("step", name, step_text, rel, i, stripped)
            continue
        for m in KV_RE.finditer(stripped):
            key = m.group("key")
            val = m.group("val").strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            if looks_secret_key(key):
                continue
            # skip obvious code punctuation false positives
            if key.lower() in {"if", "for", "while", "return", "import", "from", "def", "class", "with", "and", "or"}:
                continue
            if only_if_new and (key, value_to_str(val)) in existing:
                continue
            unit = None
            um = UNIT_RE.match(val) or (UNIT_RE.search(stripped[m.end(): m.end() + 12]) if True else None)
            if um and (m.end() <= (stripped.find(um.group(0)) if um.group(0) in stripped else m.end()) + 12):
                # unit immediately after value
                tail = stripped[m.end(): m.end() + 12]
                um2 = UNIT_RE.match(val) or UNIT_RE.match(val + tail)
                # simpler: unit attached to val or immediately following
            um3 = UNIT_RE.match(val)
            if um3:
                unit = um3.group("unit")
            else:
                tail = stripped[m.end():].lstrip()
                um4 = re.match(r"(°C|℃|K|kPa|MPa|mL|ml|µL|uL|mg|g|kg|mM|μM|uM|rpm|min|h|s|Hz|mm|µm|nm|%)\b", tail)
                if um4:
                    unit = um4.group(1)
            inv.add(classify_key(key), key, val, rel, i, stripped, unit=unit)
        em = EPOCH_RE.search(stripped)
        if em:
            if em.group(2):
                inv.add("setting", "epochs_observed", f"{em.group(1)}/{em.group(2)}", rel, i, stripped, applies_to="training")
            else:
                inv.add("setting", "epoch_mentioned", em.group(1), rel, i, stripped, applies_to="training")
        es = EARLY_STOP_RE.search(stripped)
        if es:
            val = es.group(1) or "mentioned"
            inv.add("setting", "early_stopping", val, rel, i, stripped, applies_to="training")


def extract_pdf_if_possible(inv: Inventory, path: Path, work_dir: Path, input_root: Path) -> Path | None:
    """If pdftotext is available, write a sidecar text file and return it."""
    import shutil
    import subprocess

    tool = shutil.which("pdftotext")
    if not tool:
        inv.warnings.append(f"{rel_to(path, input_root)}: PDF present but pdftotext is not available; not inventing text")
        inv.files_skipped.append({"path": rel_to(path, input_root), "reason": "pdf-no-pdftotext"})
        return None
    dest = work_dir / (rel_to(path, input_root) + ".pdftotext.txt")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [tool, "-layout", "-enc", "UTF-8", str(path), str(dest)],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        inv.warnings.append(f"{rel_to(path, input_root)}: pdftotext failed ({exc})")
        inv.files_skipped.append({"path": rel_to(path, input_root), "reason": f"pdftotext-failed:{exc}"})
        return None
    if proc.returncode != 0 or not dest.is_file():
        inv.warnings.append(f"{rel_to(path, input_root)}: pdftotext exit {proc.returncode}")
        inv.files_skipped.append({"path": rel_to(path, input_root), "reason": "pdftotext-nonzero"})
        return None
    return dest


def extract_file(inv: Inventory, path: Path, rel: str, text: str) -> None:
    name_l = path.name.lower()
    suffix = path.suffix.lower()
    if (
        name_l in {"requirements.txt", "requirements-dev.txt"}
        or name_l.endswith(".in")
        or ("requirements" in name_l and name_l.endswith((".txt", ".in", ".pip")))
    ):
        extract_requirements(inv, text, rel)
        return
    if suffix in {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf"}:
        extract_structured(inv, path, text, rel)
        # logs-like keys already flattened; still pick commands and steps
        if suffix in {".ini", ".cfg", ".conf"}:
            extract_kv_lines(inv, text, rel, only_if_new=True)
        return
    if suffix == ".py":
        extract_python(inv, text, rel)
        return
    if suffix in {".log", ".txt", ".md", ".rst", ".tex", ".sh", ".bash", ".csv", ".tsv"} or name_l.endswith(".log"):
        extract_kv_lines(inv, text, rel)
        return
    extract_kv_lines(inv, text, rel)


def _conflict_key(name: str) -> str | None:
    """Group aliases of the same logical parameter.

    Generic leaves such as version/name/metrics stay bound to their full path
    so two baselines or two metric names are not treated as a conflict.
    """
    leaf = re.sub(r"\[\d+\]", "", name.split(".")[-1]).lower().replace("-", "_")
    if leaf in OBSERVATION_LEAVES:
        return None
    aliases = {
        "lr": "learning_rate",
        "learningrate": "learning_rate",
        "random_seed": "seed",
        "randomseed": "seed",
        "rng_seed": "seed",
        "torch_seed": "seed",
        "max_epochs": "epochs",
        "val_ratio": "split.val",
        "valid_ratio": "split.val",
        "train_ratio": "split.train",
        "test_ratio": "split.test",
    }
    generic = {
        "name", "path", "type", "id", "key", "value", "note", "title",
        "language", "version", "revision", "metrics", "metric", "tag",
    }
    if leaf in generic:
        return name
    if leaf in aliases:
        return aliases[leaf]
    return leaf


def find_conflicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        if it.get("source_role") == "manuscript":
            continue
        alias = _conflict_key(it["name"])
        if not alias:
            continue
        buckets.setdefault(alias, []).append(it)
    conflicts = []
    for name, group in sorted(buckets.items()):
        values = []
        seen = set()
        for it in group:
            key = (it["value"], it.get("unit"))
            if key in seen:
                continue
            # skip obviously different fields that share a short leaf like "name"
            if name in {"name", "path", "type", "id", "key", "value"}:
                continue
            seen.add(key)
            values.append(it)
        # numeric compare: 1 and 1.0 are the same
        unique_nums = {it["value_num"] for it in values if it["value_num"] is not None}
        unique_strs = {it["value"] for it in values if it["value_num"] is None}
        numeric_conflict = len({round(n, 12) for n in unique_nums}) > 1
        string_conflict = len(unique_strs) > 1 and not unique_nums
        mixed = unique_nums and unique_strs
        if numeric_conflict or string_conflict or mixed:
            # For mixed, only if strings aren't just the same number formatted
            if mixed and not numeric_conflict:
                coerced = True
                for it in values:
                    if it["value_num"] is None:
                        coerced = False
                if coerced:
                    continue
            conflicts.append({
                "name": name,
                "values": [
                    {
                        "value": it["value"],
                        "unit": it.get("unit"),
                        "source": it["source"],
                        "item_id": it["id"],
                    }
                    for it in values
                ],
                "note": "Same parameter has different values in the materials. Do not pick one silently.",
            })
    return conflicts


EXPECTED_COVERAGE = [
    ("setting", ["seed", "random_seed"], "随机种子未在材料中出现"),
    ("setting", ["device", "gpu", "cuda", "hardware", "cpu"], "硬件或运行设备未在材料中出现"),
    ("setting", ["epochs", "max_epochs", "max_steps", "epoch_mentioned", "epochs_observed"], "训练轮数或步数未在材料中出现"),
    ("setting", ["runs", "repeats", "n_runs", "num_runs", "n_replicates", "replicates"], "重复次数或独立运行次数未在材料中出现"),
    ("parameter", ["learning_rate", "lr"], "学习率未在材料中出现（若本案例不是学习类实验，可忽略）"),
    ("dataset", ["dataset", "data", "corpus", "data_path", "data_dir"], "数据集名称或路径未在材料中出现"),
    ("dataset", ["split", "train", "val", "test", "train_ratio", "split.train"], "数据集划分未在材料中明确给出"),
    ("reproducibility", ["command"], "复现命令未在材料中出现"),
    ("reproducibility", ["commit", "git_commit", "sha", "git", "revision"], "代码版本或 commit 未在材料中出现"),
    ("reproducibility", ["dependency"], "软件依赖版本未在材料中出现"),
    ("control", ["baseline", "control", "ablation"], "基线或对照未在材料中出现"),
]


def leaf_name(name: str) -> str:
    return re.sub(r"\[\d+\]", "", name.split(".")[-1]).lower().replace("-", "_")


def find_gaps(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    present_leaves = set()
    present_full = set()
    cats = set()
    for it in items:
        present_leaves.add(leaf_name(it["name"]))
        present_full.add(it["name"].lower())
        cats.add(it["category"])
        for part in it["name"].lower().split("."):
            present_leaves.add(re.sub(r"\[\d+\]", "", part).replace("-", "_"))
    gaps = []
    for cat, keys, message in EXPECTED_COVERAGE:
        if any(k.lower().replace("-", "_") in present_leaves or k.lower() in present_full for k in keys):
            continue
        # also prefix match (dependency.sklearn)
        if any(leaf.startswith(k.lower().replace("-", "_")) or k.lower().replace("-", "_") in leaf for leaf in present_leaves for k in keys):
            continue
        gaps.append({
            "category": cat,
            "missing": keys,
            "message": message,
            "kind": "material_gap",
            "action": "ask the author; do not invent a value",
        })
    for cat in CATEGORIES:
        if cat not in cats:
            gaps.append({
                "category": cat,
                "missing": [cat],
                "message": f"材料中未抽出任何「{cat}」类要素",
                "kind": "category_empty",
                "action": "ask the author; do not invent a value",
            })
    return gaps


def render_parameter_table(items: list[dict[str, Any]]) -> str:
    rows = [it for it in items if it["category"] in {"parameter", "setting", "dataset", "control", "reproducibility"}]
    lines = [
        "# 参数与来源表",
        "",
        "本表只列出从材料中抽出的条目，不含推断值。冲突项请先看 `gaps_and_questions.md`，不要自行取舍。",
        "",
        "| ID | 类别 | 名称 | 取值 | 单位 | 作用对象 | 来源 |",
        "|----|------|------|------|------|----------|------|",
    ]
    for it in rows:
        src = it["source"]
        src_s = f"{src['path']}:{src['line']}"
        unit = it.get("unit") or ""
        applies = it.get("applies_to") or ""
        def cell(s: Any) -> str:
            return str(s).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {it['id']} | {it['category']} | {cell(it['name'])} | {cell(it['value'])} | {cell(unit)} | {cell(applies)} | {cell(src_s)} |"
        )
    if len(rows) == 0:
        lines.append("| — | — | — | — | — | — | 材料中未抽出参数 |")
    lines.append("")
    return "\n".join(lines)


def render_checklist(items: list[dict[str, Any]], gaps: list[dict[str, Any]], conflicts: list[dict[str, Any]]) -> str:
    def values_for(*leaves: str) -> list[str]:
        out = []
        want = {x.lower().replace("-", "_") for x in leaves}
        for it in items:
            if leaf_name(it["name"]) in want or any(w in it["name"].lower() for w in want):
                src = it["source"]
                out.append(f"- {it['name']} = {it['value']}  （{src['path']}:{src['line']}）")
        return out

    lines = [
        "# 复现清单（仅材料中出现的项）",
        "",
        "没有来源的格子保持为空并标为 [GAP]，不要补写。",
        "",
        "## 代码与环境",
    ]
    block = values_for("commit", "git_commit", "sha", "revision", "dependency", "python", "python_version")
    lines.extend(block or ["- [GAP] 代码版本、环境或依赖在材料中不足"])
    lines += ["", "## 运行命令"]
    block = values_for("command", "cmd", "entrypoint")
    lines.extend(block or ["- [GAP] 材料未给出可执行命令"])
    lines += ["", "## 数据获取"]
    block = values_for("dataset", "data_path", "data_dir", "url", "download", "path")
    # filter path-only noise somewhat
    lines.extend(block or ["- [GAP] 材料未给出数据获取方式"])
    lines += ["", "## 随机种子与重复"]
    block = values_for("seed", "random_seed", "split_seed", "runs", "repeats", "n_runs", "replicates")
    lines.extend(block or ["- [GAP] 材料未给出随机种子或重复次数"])
    lines += ["", "## 已发现的冲突"]
    if conflicts:
        for c in conflicts:
            vals = "; ".join(f"{v['value']} @ {v['source']['path']}:{v['source']['line']}" for v in c["values"])
            lines.append(f"- [CONFLICT] {c['name']}: {vals}")
    else:
        lines.append("- 未发现同名参数取值冲突（仅就已抽出项而言）")
    lines += ["", "## 材料缺口"]
    if gaps:
        for g in gaps:
            lines.append(f"- [GAP] {g['message']}")
    else:
        lines.append("- 常见复现字段在材料中都能找到对应来源（仍须人工确认是否写全）")
    lines.append("")
    return "\n".join(lines)


def render_gaps_md(gaps: list[dict[str, Any]], conflicts: list[dict[str, Any]], warnings: list[str]) -> str:
    lines = [
        "# 缺口、冲突与需人工确认项",
        "",
        "以下内容必须交给作者确认。不要为了让段落通顺而补写数值或步骤。",
        "",
        "## 冲突",
    ]
    if conflicts:
        for c in conflicts:
            lines.append(f"- [CONFLICT] **{c['name']}**")
            for v in c["values"]:
                lines.append(f"  - {v['value']}  ← {v['source']['path']}:{v['source']['line']}  （`{v['source']['snippet']}`）")
            lines.append("  - 请作者指定正文应采用的取值，并说明其余来源是否为覆盖、旧日志或笔误。")
    else:
        lines.append("- 未发现同名参数的取值冲突。")
    lines += ["", "## 材料缺口"]
    if gaps:
        for g in gaps:
            lines.append(f"- [GAP] {g['message']}（类别：{g['category']}；处理：{g['action']}）")
    else:
        lines.append("- 预置的常见字段检查未发现缺口。这不表示案例材料已经完备。")
    lines += ["", "## 抽取告警"]
    if warnings:
        for w in warnings:
            lines.append(f"- {w}")
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def render_scaffold(
    items: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    case_id: str,
) -> str:
    def section_items(cat: str) -> list[dict[str, Any]]:
        return [it for it in items if it["category"] == cat]

    lines = [
        "# 方法与实验（材料锁定草稿）",
        "",
        "本稿只使用要素清单中已经出现的事实。方括号中的 [GAP]、[CONFLICT]、[CONFIRM] 必须保留到作者确认，不得用材料外的数字、步骤或条件填上。",
        f"输入标识 case_id：{case_id if case_id else '（运行时未提供，未编造）'}。",
        "",
        "> 这是可继续编辑的结构化底稿，不是最终发表稿。Agent 可以改写成连贯段落，但改写后每一个数字、版本、种子、划分、命令和仪器都必须仍能在来源表中找到。",
        "",
        "## 1. 方法步骤",
        "",
    ]
    steps = section_items("step")
    if steps:
        for it in steps:
            src = it["source"]
            lines.append(f"1. {it['value']}  `[来源: {src['path']}:{src['line']}]`")
        lines.append("")
        lines.append("写段落时保持步骤顺序，不要把多步压成一句而不标来源。若某步缺少输入、操作、输出或判断条件，标 [CONFIRM]。")
    else:
        lines.append("[GAP] 材料中没有抽出可执行的步骤序列。请作者补充每步的输入、操作、输出与判断条件，不要编造流程。")
    lines += ["", "## 2. 实验设置", ""]
    settings = section_items("setting")
    if settings:
        lines.append("以下条件和流程分开记录，避免把训练、验证、测试写串。")
        lines.append("")
        for it in settings:
            src = it["source"]
            unit = f" {it['unit']}" if it.get("unit") else ""
            lines.append(f"- {it['name']}：{it['value']}{unit}  `[来源: {src['path']}:{src['line']}]`")
    else:
        lines.append("[GAP] 材料中未抽出硬件、软件版本、运行环境、随机种子或重复次数等设置。")
    # conflicts related to settings
    if conflicts:
        lines.append("")
        lines.append("设置或参数冲突（正文不得自行裁定）：")
        for c in conflicts:
            vals = " vs ".join(f"{v['value']}（{v['source']['path']}:{v['source']['line']}）" for v in c["values"])
            lines.append(f"- [CONFLICT] {c['name']}: {vals}")
    lines += ["", "## 3. 参数与来源", ""]
    params = section_items("parameter")
    if params:
        lines.append("正文中的数值必须与下表一致。完整表见 `parameter_table.md`。")
        lines.append("")
        lines.append("| 名称 | 取值 | 单位 | 来源 |")
        lines.append("|------|------|------|------|")
        for it in params:
            src = it["source"]
            unit = it.get("unit") or ""
            lines.append(f"| {it['name']} | {it['value']} | {unit} | {src['path']}:{src['line']} |")
    else:
        lines.append("[GAP] 材料中未抽出带取值的方法参数。")
    lines += ["", "## 4. 数据集与划分", ""]
    data_items = section_items("dataset")
    if data_items:
        for it in data_items:
            src = it["source"]
            unit = f" {it['unit']}" if it.get("unit") else ""
            lines.append(f"- {it['name']}：{it['value']}{unit}  `[来源: {src['path']}:{src['line']}]`")
    else:
        lines.append("[GAP] 材料中未抽出数据集名称、版本、规模、预处理或划分方式。")
    lines += ["", "## 5. 对照实验", ""]
    controls = section_items("control")
    if controls:
        for it in controls:
            src = it["source"]
            lines.append(f"- {it['name']}：{it['value']}  `[来源: {src['path']}:{src['line']}]`")
        lines.append("")
        lines.append("[CONFIRM] 材料若未写明对照是否同预算、评价指标与统计方式，不要写成已经可比。")
    else:
        lines.append("[GAP] 材料中未抽出基线或对照。不要断言“优于基线”。")
    lines += ["", "## 6. 可复现性与限制条件", ""]
    repro = section_items("reproducibility")
    if repro:
        for it in repro:
            src = it["source"]
            lines.append(f"- {it['name']}：{it['value']}  `[来源: {src['path']}:{src['line']}]`")
    else:
        lines.append("[GAP] 材料中未抽出代码版本、环境、命令或数据获取方式。")
    # limitations: only if present in items as names containing limit/limitation/failure
    limits = [it for it in items if any(w in it["name"].lower() or w in str(it["value"]).lower() for w in ("limit", "limitation", "restriction", "failure", "限制", "失效", "适用范围"))]
    lines += ["", "### 限制条件"]
    if limits:
        for it in limits:
            src = it["source"]
            lines.append(f"- {it['value']}  `[来源: {src['path']}:{src['line']}]`")
        lines.append("")
        lines.append("限制条件应指向材料中的具体失效场景或适用范围，不要改写成套话。")
    else:
        lines.append("[GAP] 材料未给出具体失效场景或适用范围。请作者确认，例如在何种数据分布、硬件或超参范围之外结果可能不成立。不要用“仍有不足”之类空话代替。")
    lines += ["", "## 待确认摘要", ""]
    if conflicts or gaps:
        for c in conflicts:
            lines.append(f"- [CONFLICT] {c['name']}")
        for g in gaps:
            lines.append(f"- [GAP] {g['message']}")
    else:
        lines.append("- 预置检查未列出额外缺口，仍须作者通读并确认没有漏项。")
    lines.append("")
    return "\n".join(lines)


def source_role_for(path: Path) -> str:
    name = path.name
    if name in SKIP_EXTRACT_NAMES:
        return "skip"
    if MANUSCRIPT_NAME_RE.search(name):
        return "manuscript"
    suffix = path.suffix.lower()
    lname = name.lower()
    if suffix in {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".conf", ".log", ".py", ".csv", ".tsv"}:
        return "primary"
    if "requirements" in lname or lname.endswith((".in", ".pip")):
        return "primary"
    if suffix in {".md", ".txt", ".rst", ".tex", ".sh", ".bash"}:
        return "notes"
    return "notes"


def build_inventory(roots: list[Path], work_dir: Path, label_root: Path) -> Inventory:
    inv = Inventory()
    seen: set[Path] = set()
    seen_hash: set[str] = set()
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(discover_files(root))
    for path in files:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        role = source_role_for(path)
        if role == "skip":
            inv.files_skipped.append({"path": rel_to(path, label_root) if label_root.exists() else str(path), "reason": "meta-or-artifact"})
            continue
        try:
            digest = path.read_bytes()
            import hashlib
            h = hashlib.sha256(digest).hexdigest()
        except OSError:
            h = ""
        if h and h in seen_hash:
            inv.files_skipped.append({"path": rel_to(path, label_root) if label_root.exists() else str(path), "reason": "duplicate-content"})
            continue
        if h:
            seen_hash.add(h)
        rel = rel_to(path, label_root) if label_root.exists() else str(path)
        if path.suffix.lower() == ".pdf":
            sidecar = extract_pdf_if_possible(inv, path, work_dir, label_root)
            if sidecar is None:
                continue
            path = sidecar
            rel = rel_to(sidecar, work_dir)
            text, enc, warns = read_text(path)
            inv.warnings.extend(warns)
            inv.files_read.append({"path": rel, "encoding": enc, "kind": "pdf-sidecar", "source_role": role})
            before = len(inv.items)
            extract_file(inv, path, rel, text)
            for it in inv.items[before:]:
                it["source_role"] = role
            continue
        if not is_probably_text(path):
            inv.files_skipped.append({"path": rel, "reason": "non-text-or-binary"})
            continue
        if path.stat().st_size > 2_000_000:
            inv.files_skipped.append({"path": rel, "reason": "too-large"})
            inv.warnings.append(f"{rel}: skipped because it is larger than 2MB; not sampled inventively")
            continue
        text, enc, warns = read_text(path)
        inv.warnings.extend(warns)
        inv.files_read.append({"path": rel, "encoding": enc, "bytes": path.stat().st_size, "source_role": role})
        before = len(inv.items)
        extract_file(inv, path, rel, text)
        for it in inv.items[before:]:
            it["source_role"] = role
    return inv


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract methods/experiments elements from materials.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--case-id", default="")
    parser.add_argument("--extra-root", action="append", default=[])
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    roots = [input_dir, work_dir]
    for extra in args.extra_root:
        roots.append(Path(extra))
    inv = build_inventory(roots, work_dir, input_dir if input_dir.exists() else work_dir)

    # Deduplicate exact same name+value+source line
    uniq = []
    seen_keys = set()
    for it in inv.items:
        key = (it["name"], it["value"], it["source"]["path"], it["source"]["line"])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        uniq.append(it)
    inv.items = uniq

    conflicts = find_conflicts(inv.items)
    gaps = find_gaps(inv.items)
    payload = {
        "case_id": args.case_id,
        "case_id_copied_not_invented": True,
        "n_items": len(inv.items),
        "n_conflicts": len(conflicts),
        "n_gaps": len(gaps),
        "files_read": inv.files_read,
        "files_skipped": inv.files_skipped,
        "warnings": inv.warnings,
        "items": inv.items,
        "conflicts": conflicts,
        "gaps": gaps,
    }
    write_json(work_dir / "element_inventory.json", payload)
    write_json(output_dir / "element_inventory.json", payload)
    write_json(work_dir / "conflicts.json", conflicts)
    write_text(output_dir / "parameter_table.md", render_parameter_table(inv.items))
    write_json(output_dir / "parameter_table.json", [it for it in inv.items])
    write_text(output_dir / "reproducibility_checklist.md", render_checklist(inv.items, gaps, conflicts))
    write_text(output_dir / "gaps_and_questions.md", render_gaps_md(gaps, conflicts, inv.warnings))
    write_text(output_dir / "methods_chapter.scaffold.md", render_scaffold(inv.items, gaps, conflicts, args.case_id))
    write_text(work_dir / "methods_chapter.scaffold.md", render_scaffold(inv.items, gaps, conflicts, args.case_id))
    print(f"extracted {len(inv.items)} items, {len(conflicts)} conflicts, {len(gaps)} gaps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
