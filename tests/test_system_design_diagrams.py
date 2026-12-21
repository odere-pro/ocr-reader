from pathlib import Path

import pytest
from defusedxml import ElementTree

pytestmark = pytest.mark.req("REQ-28")

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS = ROOT / "docs" / "diagrams"
DESIGN_DOC = ROOT / "docs" / "system-design.md"
SVG = "{http://www.w3.org/2000/svg}"
EXPECTED = ("target-architecture", "data-flow", "model-call", "module-layout", "sidecar-down")
TARGET_COMPONENTS = {
    "cli": "src/adapters/cli",
    "api": "src/adapters/api",
    "mcp": "src/adapters/mcp",
    "worker": "src/adapters/worker",
    "dashboard": "src/adapters/dashboard",
    "wiring.py": "src/wiring.py",
    "ParseStatementService": "src/application/pipeline/pipeline.py",
    "readers": "src/adapters/readers",
    "recipes": "src/adapters/recipes",
    "gates": "src/domain/checks/gates",
    "sidecar_client": "src/adapters/sidecar_client",
    "frames, secure": "src/ops/frames",
    "gateway": "src/ops/gateway",
    "observe": "src/ops/observe",
    "run DB": "src/adapters/store",
    "readiness": "src/adapters/sidecar/handlers.py",
    "sidecar-eval": "compose.yaml",
}


def _texts(name: str) -> set[str]:
    tree = ElementTree.parse(DIAGRAMS / f"{name}.svg")
    return {el.text for el in tree.iter(f"{SVG}text") if el.text}


@pytest.mark.parametrize("name", EXPECTED)
def test_each_diagram_parses_as_svg_with_a_title(name: str) -> None:
    root = ElementTree.parse(DIAGRAMS / f"{name}.svg").getroot()
    assert root is not None
    assert root.tag == f"{SVG}svg"
    assert root.find(f"{SVG}title") is not None


def test_the_diagram_folder_holds_exactly_the_embedded_diagrams() -> None:
    doc = DESIGN_DOC.read_text(encoding="utf-8")
    assert sorted(p.stem for p in DIAGRAMS.glob("*.svg")) == sorted(EXPECTED)
    assert all(f"](diagrams/{name}.svg)" in doc for name in EXPECTED)


def test_no_diagram_loads_a_script_or_an_outside_resource() -> None:
    for path in DIAGRAMS.glob("*.svg"):
        text = path.read_text(encoding="utf-8")
        assert "<script" not in text
        assert "href=" not in text
        assert "@import" not in text


def test_each_component_of_the_target_architecture_is_drawn_and_exists() -> None:
    drawn = _texts("target-architecture")
    assert set(TARGET_COMPONENTS) <= drawn
    assert [name for name, path in TARGET_COMPONENTS.items() if not (ROOT / path).exists()] == []
