# ChessMate — Architecture Guide

## Purpose
ChessMate is an autonomous physical chess player using the Hiwonder ArmPi Pro. It observes the chessboard, identifies the human's move, chooses a legal reply, plans robot movements, executes them and verifies the resulting board.

## Directory structure

```text
ChessMate/
├── src/
│   ├── core/
│   ├── vision/
│   ├── chess_engine/
│   ├── motion_planner/
│   ├── hardware/
│   └── orchestrator/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── fixtures/
│   └── test_images/
├── config/
├── simulation/
├── scripts/
├── logs/
├── manufacturer_reference/
└── project_documentation/
    └── architecture/
        └── README.md
```

## Directory responsibilities

| Directory | Responsibility |
|---|---|
| src/ | Application source code. |
| src/core/ | Shared data contracts, configuration validation, coordinate transformations and domain errors. |
| src/vision/ | Board localization, image processing, square occupancy and color classification, human move inference and visual alignment. |
| src/chess_engine/ | Chess rules, game state and move selection using python-chess and Stockfish; scripted engine for tests. |
| src/motion_planner/ | Convert chess moves into robot commands, including safe pick-and-place, zone navigation, reachability and special moves. |
| src/hardware/ | Common BaseRobot interface, offline MockRobot, and physical ArmPiRobot adapter in Phase 2. |
| src/orchestrator/ | Coordinate the game loop, turns, execution, verification, recovery and human assistance. |
| tests/ | All project tests and supporting test assets. |
| tests/unit/ | Test individual modules in isolation. |
| tests/integration/ | Test interactions and complete simulated games. |
| tests/contract/ | Check that robot implementations satisfy the shared interface and safety constraints. |
| tests/fixtures/ | Reusable test configurations, synthetic data and test helpers. |
| tests/test_images/ | Static and synthetic chessboard images and expected results for vision tests. |
| config/ | YAML settings, board dimensions, movement limits, camera and per-zone calibration. |
| simulation/ | Optional visual representation of the game and robot movements; uses the shared MockRobot rather than duplicating its logic. |
| scripts/ | Convenience scripts for setup, running the game, simulation and calibration. |
| logs/ | Runtime records of moves, robot actions and errors; generated logs should normally be excluded from Git. |
| manufacturer_reference/ | Read-only manufacturer documentation, SDK and official examples. |
| project_documentation/ | Project requirements, design decisions and development documentation. |
| project_documentation/architecture/ | Architecture explanations and diagrams. |

## Game flow

```mermaid
flowchart TD
    A["Capture board image"] --> B["Vision: infer human move"]
    B --> C["Chess engine: validate and select reply"]
    C --> D["Motion planner: generate robot commands"]
    D --> E["Hardware: execute commands"]
    E --> F["Vision: verify resulting board"]
    F -->|Verified| A
    F -->|Mismatch| G["Orchestrator: safe recovery or human help"]
    G -->|Resolved| A
```

The orchestrator coordinates all stages. The core package provides shared contracts. Domain modules communicate through those contracts and do not import one another directly; the orchestrator wires them together.

## Mobile robot design
The specification assumes that the arm can reach only half of the board from a stationary pose. The board is divided into NEAR_SIDE and FAR_SIDE standing zones. Cross-zone moves require a safe carry pose, perimeter navigation and fiducial-based alignment before placing a piece. Each zone has its own calibration and captured-piece storage. Reachability, collision avoidance and physical accuracy must be verified before live operation.

## Development phases
1. **Phase 1 — PC development:** Implement and test pure Python modules, chess logic, vision, motion planning and game orchestration using MockRobot. No ROS or Hiwonder imports in the offline modules.
2. **Phase 2 — Physical integration:** Implement the ArmPiRobot adapter, verify manufacturer APIs on the actual robot, calibrate the camera and arm for each zone, and perform incremental supervised hardware tests. Keep the pure logic independent of the physical hardware.

## Architecture rules
- Use English names for folders, files, code and specifications.
- Keep manufacturer reference material read-only.
- Do not invent Hiwonder APIs or ROS topics. Mark unverified hardware calls with `# TODO: VERIFY_ON_ROBOT`.
- Keep hardware-specific imports isolated inside `src/hardware/armpi_robot.py`.
- Validate movement plans before execution and verify board state after execution.
- Keep all test assets under `tests/`.
- Update documentation when architecture or paths change.

This guide describes the intended architecture, not implemented or tested functionality.
