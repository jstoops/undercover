"""Serve the context layer on the laptop: uv run -m context"""

from context.server import build_server

if __name__ == "__main__":
    build_server(None).run(transport="streamable-http")
