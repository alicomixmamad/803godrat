from fastapi import FastAPI, Request, Form, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import uvicorn, shutil, os, uuid, asyncio
from datetime import datetime
from typing import List

app = FastAPI()

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
templates = Jinja2Templates(directory="templates")

game_state = {
    "status": "waiting", 
    "letter": "",
    "time_left": 0,
    "players": {}, 
}

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="player.html", context={})

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html", context={})

# --- بخش جدید: API وضعیت برای Polling ---
@app.get("/api/state")
async def get_state():
    return JSONResponse({
        "status": game_state["status"],
        "letter": game_state["letter"],
        "time_left": game_state["time_left"],
        "players": [
            {"id": pid, "name": p["name"], "submission": p["submission"], "score": p["score"]}
            for pid, p in game_state["players"].items()
        ]
    })

@app.post("/api/join")
async def join_game(name: str = Form(...)):
    player_id = str(uuid.uuid4())
    game_state["players"][player_id] = {"name": name, "submission": None, "score": 0}
    return {"player_id": player_id, "name": name}

@app.post("/api/upload/{player_id}")
async def upload_image(player_id: str, file: UploadFile = File(...)):
    if player_id not in game_state["players"]: return {"error": "Player not found"}
    file_extension = file.filename.split(".")[-1]
    file_name = f"{player_id}_{datetime.now().strftime('%H%M%S')}.{file_extension}"
    file_path = f"uploads/{file_name}"
    with open(file_path, "wb") as buffer: shutil.copyfileobj(file.file, buffer)
    game_state["players"][player_id]["submission"] = f"/uploads/{file_name}"
    return {"status": "ok", "path": f"/uploads/{file_name}"}

@app.post("/api/admin/start")
async def start_round(letter: str = Form(...), time_in_seconds: int = Form(...)):
    game_state["status"] = "playing"
    game_state["letter"] = letter
    game_state["time_left"] = time_in_seconds
    for p in game_state["players"].values():
        p["submission"] = None; p["score"] = 0
    
    async def countdown():
        while game_state["time_left"] > 0:
            await asyncio.sleep(1)
            game_state["time_left"] -= 1
        game_state["status"] = "upload_phase"
    
    asyncio.create_task(countdown())
    return {"status": "started"}

@app.post("/api/admin/score")
async def submit_scores(scores: dict):
    for pid, score in scores.items():
        if pid in game_state["players"]: game_state["players"][pid]["score"] = int(score)
    game_state["status"] = "scoring"
    return {"status": "ok"}

@app.post("/api/admin/reset")
async def reset_game():
    game_state["status"] = "waiting"
    game_state["letter"] = ""
    game_state["time_left"] = 0
    for p in game_state["players"].values(): p["submission"] = None
    return {"status": "ok"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
