from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from api.universal_search import router as universal_router
from api.phone_lookup_mvp import router as mvp_router

app = FastAPI(title="Universal Search API")

app.include_router(universal_router)
app.include_router(mvp_router)

# Templates
templates = Jinja2Templates(directory="templates")

@app.get("/health")
async def health_check():
    return {"status": "ok", "version": "1.0.0"}

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
