from pathlib import Path

import yaml

COMPOSE_FILE = Path(__file__).parents[3] / "docker-compose.yml"


def test_the_backend_image_is_built_once() -> None:
    services = yaml.safe_load(COMPOSE_FILE.read_text())["services"]
    backend = {
        name: service
        for name, service in services.items()
        if service.get("image") == "document-intelligence-backend"
    }

    assert set(backend) == {"migrate", "api", "worker-cpu", "worker-llm", "beat"}
    assert [name for name, service in backend.items() if "build" in service] == ["migrate"]
    assert all(service["pull_policy"] == "never" for service in backend.values())
