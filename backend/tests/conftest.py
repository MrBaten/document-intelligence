import os

os.environ["POSTGRES_DB"] = os.environ.get("TEST_DATABASE", "docintel_test")
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough"
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6380/15")
os.environ["OPENROUTER_API_KEY"] = "test-key"
os.environ["LLM_MODEL"] = "test/model"
os.environ["LLM_VISION_MODEL"] = "test/vision-model"
