import logging
import random
from typing import Any, Dict

from reachy_mini_agora_web_sdk.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)

# Initialize dance library
try:
    from reachy_mini_dances_library.collection.dance import AVAILABLE_MOVES
    from reachy_mini_agora_web_sdk.dance_emotion_moves import DanceQueueMove, RandomDanceLoopMove

    DANCE_AVAILABLE = True
except ImportError as e:
    logger.warning(f"Dance library not available: {e}")
    AVAILABLE_MOVES = {}
    DANCE_AVAILABLE = False


class Dance(Tool):
    """Play a named dance, a finite random sequence, or an endless random loop."""

    name = "dance"
    description = "Play a named dance, a finite random sequence, or an endless random loop."
    parameters_schema = {
        "type": "object",
        "properties": {
            "move": {
                "type": "string",
                "description": """Name of the move; use 'random' or omit for random.
                                    Here is a list of the available moves:
                                        simple_nod: A simple, continuous up-and-down nodding motion.
                                        head_tilt_roll: A continuous side-to-side head roll (ear to shoulder).
                                        side_to_side_sway: A smooth, side-to-side sway of the entire head.
                                        dizzy_spin: A circular 'dizzy' head motion combining roll and pitch.
                                        stumble_and_recover: A simulated stumble and recovery with multiple axis movements. Good vibes
                                        interwoven_spirals: A complex spiral motion using three axes at different frequencies.
                                        sharp_side_tilt: A sharp, quick side-to-side tilt using a triangle waveform.
                                        side_peekaboo: A multi-stage peekaboo performance, hiding and peeking to each side.
                                        yeah_nod: An emphatic two-part yeah nod using transient motions.
                                        uh_huh_tilt: A combined roll-and-pitch uh-huh gesture of agreement.
                                        neck_recoil: A quick, transient backward recoil of the neck.
                                        chin_lead: A forward motion led by the chin, combining translation and pitch.
                                        groovy_sway_and_roll: A side-to-side sway combined with a corresponding roll for a groovy effect.
                                        chicken_peck: A sharp, forward, chicken-like pecking motion.
                                        side_glance_flick: A quick glance to the side that holds, then returns.
                                        polyrhythm_combo: A 3-beat sway and a 2-beat nod create a polyrhythmic feel.
                                        grid_snap: A robotic, grid-snapping motion using square waveforms.
                                        pendulum_swing: A simple, smooth pendulum-like swing using a roll motion.
                                        jackson_square: Traces a rectangle via a 5-point path, with sharp twitches on arrival at each checkpoint.
                """,
            },
            "repeat": {
                "type": "integer",
                "description": "Repeat count. For move='random', repeat<=0 means keep dancing until stop_dance.",
            },
        },
        "required": [],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Play a named dance, a finite random sequence, or an endless random loop."""
        if not DANCE_AVAILABLE:
            return {"error": "Dance system not available"}

        move_name_raw = kwargs.get("move")
        move_name = str(move_name_raw).strip() if move_name_raw is not None else "random"
        repeat = int(kwargs.get("repeat", 1))

        logger.info("Tool call: dance move=%s repeat=%d", move_name, repeat)
        movement_manager = deps.movement_manager
        available_names = list(AVAILABLE_MOVES.keys())

        if not available_names:
            return {"error": "No dance moves available"}

        if move_name == "random" and repeat <= 0:
            movement_manager.queue_move(RandomDanceLoopMove(available_names))
            return {"status": "queued", "mode": "random_loop", "move": "random", "repeat": repeat}

        if move_name != "random" and move_name not in AVAILABLE_MOVES:
            return {"error": f"Unknown dance move '{move_name}'. Available: {list(AVAILABLE_MOVES.keys())}"}

        queue_count = max(1, repeat)
        queued_moves: list[str] = []
        for _ in range(queue_count):
            selected_move = random.choice(available_names) if move_name == "random" else move_name
            queued_moves.append(selected_move)
            dance_move = DanceQueueMove(selected_move)
            movement_manager.queue_move(dance_move)

        return {
            "status": "queued",
            "move": move_name,
            "repeat": queue_count,
            "queued_moves": queued_moves,
        }
