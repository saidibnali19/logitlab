"""Shared setup for the engine tests: the example data and a way to run a result's script."""

from __future__ import annotations

import contextlib
import io
import json
import runpy
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import pandas as pd

ENGINE = Path(__file__).resolve().parents[1]
ROOT = ENGINE.parents[1]
SAMPLES = ROOT / "apps" / "web" / "public" / "samples"
sys.path.insert(0, str(ENGINE))

from logitlab_engine.dataset import DatasetMeta  # noqa: E402
from logitlab_engine.pipeline import run_analysis  # noqa: E402
from logitlab_engine.serialize import clean  # noqa: E402
from logitlab_engine.validate import validate_result  # noqa: E402


@lru_cache(maxsize=1)
def framingham() -> pd.DataFrame:
    return pd.read_csv(SAMPLES / "framingham.csv")


FRAMINGHAM_META = DatasetMeta.load("framingham")


def analyse(df: pd.DataFrame | None = None, options=None, name: str = "Framingham Heart Study") -> dict:
    """Runs the engine and returns the result as the JSON a client would read, after the contract check."""
    result, _ = run_analysis(framingham() if df is None else df, name, "sample", csv_name="framingham.csv", options=options, dataset=FRAMINGHAM_META)
    plain = json.loads(json.dumps(clean(result)))
    problems = validate_result(plain)
    assert not problems, problems
    return plain


def script_coefficients(result: dict, df: pd.DataFrame) -> dict[str, float]:
    """Runs the generated reproducible script on the data and returns the coefficients it fits."""
    script = result["takeaways"]["script"]
    with tempfile.TemporaryDirectory() as folder:
        code_path = Path(folder) / script["filename"]
        csv_path = Path(folder) / "framingham.csv"
        code_path.write_text(script["code"], encoding="utf-8")
        df.to_csv(csv_path, index=False)
        argv = sys.argv
        sys.argv = [str(code_path), str(csv_path)]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                namespace = runpy.run_path(str(code_path), run_name="__main__")
        finally:
            sys.argv = argv
    return {name: float(value) for name, value in namespace["fit"].params.items()}


def expected_coefficients(result: dict) -> dict[str, float]:
    return {"const": result["whatIf"]["intercept"], **result["whatIf"]["betas"]}
