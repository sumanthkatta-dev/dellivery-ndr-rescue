"""The web server. For now it only answers a health check."""

from fastapi import FastAPI

app = FastAPI(title="Dellivery NDR rescue")


@app.get("/health")
def health() -> dict[str, str]:
    """Says the server is up. Does not call the TMS, so it costs none of the rate limit."""
    return {"status": "ok"}
