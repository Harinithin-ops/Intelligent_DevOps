"""Run locally with python -m app.local_demo to enable the development demo."""
if __name__ == "__main__":
    import uvicorn

    from app.api.auth import local_demo
    from app.main import create_app

    app = create_app()
    app.state.local_demo = True
    app.include_router(local_demo)
    uvicorn.run(app, host="127.0.0.1", port=8000, proxy_headers=False)
