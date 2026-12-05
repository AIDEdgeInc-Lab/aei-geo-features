"""0.1.6: pandas is optional at import time.

pandas is imported only inside the four DataFrame helpers. The module, the constants and the plain-math functions (haversine_distance,
validate_coordinate) work in a Python where pandas cannot be imported, for example QGIS on Linux or an OSGeo4W network install, which ship
numpy but not pandas. Each test runs in a fresh interpreter in which ``import pandas`` fails, so nothing imported earlier in the test
session can hide a module-level import.
"""
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")

BLOCK_PANDAS = textwrap.dedent(
    """
    import sys
    class _BlockPandas:
        def find_spec(self, name, path=None, target=None):
            if name == "pandas" or name.startswith("pandas."):
                raise ImportError("pandas is blocked for this test")
            return None
    sys.meta_path.insert(0, _BlockPandas())
    for _name in [m for m in sys.modules if m == "pandas" or m.startswith("pandas.")]:
        del sys.modules[_name]
    """
)


def _run(body: str) -> dict:
    code = BLOCK_PANDAS + f"\nsys.path.insert(0, {SRC!r})\n" + textwrap.dedent(body)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)  # nosec B603 - this interpreter, fixed code
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_pandas_is_really_blocked_in_the_child_interpreter():
    result = _run(
        """
        import json
        try:
            import pandas  # noqa: F401
            blocked = False
        except ImportError:
            blocked = True
        print(json.dumps({"blocked": blocked}))
        """
    )
    assert result["blocked"] is True


def test_the_package_imports_and_the_math_functions_work_without_pandas():
    result = _run(
        """
        import json, sys
        import aei_geo_features
        from aei_geo_features.geo import EARTH_RADIUS_KM, haversine_distance, validate_coordinate
        from aei_geo_features import InvalidCoordinateError
        try:
            validate_coordinate(91.0, 0.0)
            refused = False
        except InvalidCoordinateError:
            refused = True
        print(json.dumps({
            "version": aei_geo_features.__version__,
            "earth_radius_km": EARTH_RADIUS_KM,
            "toronto_montreal_km": haversine_distance(43.6532, -79.3832, 45.5017, -73.5673),
            "miles": haversine_distance(43.6532, -79.3832, 45.5017, -73.5673, unit="mi"),
            "valid": validate_coordinate(43.6532, -79.3832),
            "out_of_range_refused": refused,
            "pandas_loaded": any(m == "pandas" or m.startswith("pandas.") for m in sys.modules),
        }))
        """
    )
    assert result["version"] == "0.1.6"
    assert result["earth_radius_km"] == 6371
    assert result["toronto_montreal_km"] == pytest.approx(504.3, abs=0.5)
    assert result["miles"] == pytest.approx(result["toronto_montreal_km"] / 1.609344, rel=1e-3)
    assert result["valid"] is True and result["out_of_range_refused"] is True
    assert result["pandas_loaded"] is False


@pytest.mark.parametrize("helper", ["add_distance_to_landmark", "add_location_jitter", "normalize_coordinates", "validate_dataframe"])
def test_each_dataframe_helper_raises_a_clear_import_error_naming_pandas(helper):
    result = _run(
        f"""
        import json
        import aei_geo_features
        try:
            aei_geo_features.{helper}(None)
            print(json.dumps({{"raised": None}}))
        except ImportError as exc:
            print(json.dumps({{"raised": "ImportError", "message": str(exc)}}))
        """
    )
    assert result["raised"] == "ImportError"
    assert "requires pandas" in result["message"] and helper in result["message"]


def test_with_pandas_installed_the_helpers_behave_as_before():
    pd = pytest.importorskip("pandas")
    import aei_geo_features

    df = pd.DataFrame({"latitude": [43.6532, 45.5017], "longitude": [-79.3832, -73.5673]})
    assert aei_geo_features.validate_dataframe(df) is True
    out = aei_geo_features.add_distance_to_landmark(df, "CN_TOWER")
    assert list(out.columns) == ["latitude", "longitude", "dist_to_cn_tower_km"]
    with pytest.raises(TypeError, match="pandas DataFrame"):
        aei_geo_features.validate_dataframe([1, 2])
