import ast
from pathlib import Path

def test_core_has_no_hardware_imports():
    root = Path(__file__).resolve().parents[2] / "src/core"
    forbidden = {"rospy", "kinematics", "armpi_pro", "hiwonder_servo_msgs", "chassis_control"}
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert not any(n.name.split(".")[0] in forbidden for n in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden
