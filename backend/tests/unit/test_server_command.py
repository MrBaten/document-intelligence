import json
from pathlib import Path

from uvicorn.main import main as uvicorn_command

DOCKERFILE = Path(__file__).parents[2] / "Dockerfile"
# Node closes a connection of the web proxy after 5 seconds without a request.
NODE_IDLE_SECONDS = 5


def test_api_keeps_idle_connections_longer_than_the_web_proxy():
    # If the API closes first, a save sent at that moment is lost with a 502.
    [command] = [line for line in DOCKERFILE.read_text().splitlines() if line.startswith("CMD ")]
    name, *arguments = json.loads(command.removeprefix("CMD "))
    options = uvicorn_command.make_context(name, arguments).params
    assert options["timeout_keep_alive"] > NODE_IDLE_SECONDS
