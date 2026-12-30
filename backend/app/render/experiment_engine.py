"""Unified deterministic experiment render engine (spec + seed -> MP4 + proof.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.render.algorithm_deep_dive import render_hoare_deep_dive_short
from app.render.algorithm_race import render_sorting_race_short
from app.render.experiment_templates import (
    render_a1_binary_search,
    render_p3_galton,
    render_v1_brachistochrone,
)


class ExperimentRenderResult(BaseModel):
    template: str
    seed: int
    video_path: Path
    proof_path: Path
    duration_s: float
    content_sha256: str
    proof: dict[str, Any] = Field(default_factory=dict)
    dna: dict[str, Any] = Field(default_factory=dict)


def render_experiment_video(
    spec: dict[str, Any],
    seed: int,
    output_dir: Path,
) -> ExperimentRenderResult:
    """Render an experiment video + deterministic proof.json from (spec, seed)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(spec.get("template") or "").strip().lower()
    if not template:
        raise ValueError("spec['template'] is required")

    video_path = out_dir / f"{template}_seed_{seed}.mp4"
    proof_path = out_dir / "proof.json"

    if template == "algorithm_race":
        n_elements = int(spec.get("n") or spec.get("n_elements") or 180)
        raw = render_sorting_race_short(
            video_path,
            seed=seed,
            n_elements=n_elements,
            voice_enabled=bool(spec.get("voice_enabled", False)),
        )
        raw_proof = json.loads(Path(raw["proof_path"]).read_text(encoding="utf-8"))
        proof = {
            "template": "algorithm_race",
            "seed": seed,
            "n_elements": n_elements,
            "algorithms": raw_proof.get("algorithms", []),
            "finish_order": raw.get("finish_order", []),
            "accesses_by_algo": raw.get("accesses_by_algo", {}),
            "comparisons_by_algo": raw.get("comparisons_by_algo", {}),
        }
        proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(raw["duration_s"]),
            content_sha256=str(raw["content_sha256"]),
            proof=proof,
            dna=dict(raw.get("dna") or {}),
        )

    if template == "algorithm_deep_dive":
        n_elements = int(spec.get("n") or spec.get("n_elements") or 16)
        raw = render_hoare_deep_dive_short(
            video_path,
            seed=seed,
            n_elements=n_elements,
            voice_enabled=bool(spec.get("voice_enabled", False)),
        )
        raw_proof = json.loads(Path(raw["proof_path"]).read_text(encoding="utf-8"))
        proof = {
            "template": "algorithm_deep_dive",
            "seed": seed,
            "n_elements": n_elements,
            "algorithm": raw_proof.get("algorithm", "Hoare QuickSort"),
            "verified_sorted": bool(raw_proof.get("verified_sorted", False)),
            "summary": raw.get("summary", {}),
        }
        proof_path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(raw["duration_s"]),
            content_sha256=str(raw["content_sha256"]),
            proof=proof,
            dna={
                "concept_key": "hoare_quicksort_deep_dive",
                "mode": "algorithm_deep_dive",
            },
        )

    if template == "p3_galton":
        res = render_p3_galton(spec, seed, video_path, proof_path)
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(res["duration_s"]),
            content_sha256=str(res["content_sha256"]),
            proof=dict(res["proof"]),
            dna=dict(res["dna"]),
        )

    if template == "a1_binary_search":
        res = render_a1_binary_search(spec, seed, video_path, proof_path)
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(res["duration_s"]),
            content_sha256=str(res["content_sha256"]),
            proof=dict(res["proof"]),
            dna=dict(res["dna"]),
        )

    if template == "v1_brachistochrone":
        res = render_v1_brachistochrone(spec, seed, video_path, proof_path)
        return ExperimentRenderResult(
            template=template,
            seed=seed,
            video_path=video_path,
            proof_path=proof_path,
            duration_s=float(res["duration_s"]),
            content_sha256=str(res["content_sha256"]),
            proof=dict(res["proof"]),
            dna=dict(res["dna"]),
        )

    raise ValueError(f"Unsupported experiment template: {template}")
