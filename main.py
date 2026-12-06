from fastapi import FastAPI, Request, Form, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import uvicorn, shutil, os, uuid, asyncio
from datetime import datetime
from typing import List

app = FastAPI()

# ساخت پوشه آپلود اگر وجود نداشته باشد
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
templates = Jinja2Templates(directory="templates")

# وضعیت کلی بازی
game_state = {
    "status": "waiting",  # waiting, playing, upload_phase, scoring
    "letter": "",
    "time_left": 0,
    "players": {}, 
}

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self):
        state_to_send = {
            "status": game_state["status"],
            "letter": game_state["letter"],
            "time_left": game_state["time_left"],
            "players": [
                {"id": pid, "name": p["name"], "submission": p["submission"], "score": p["score"]}
                for pid, p in game_state["players"].items()
            ]
        }
        for connection in self.active_connections:
            try:
                await connection.send_json(state_to_send)
            except:
                pass

manager = ConnectionManager()

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="player.html", context={})

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html", context={})

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    await manager.broadcast()
    try:
        while True:
            # دریافت پیام‌های خالی از سمت کلاینت برای زنده نگه داشتن ارتباط
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.post("/api/join")
async def join_game(name: str = Form(...)):
    player_id = str(uuid.uuid4())
    game_state["players"][player_id] = {"name": name, "submission": None, "score": 0}
    await manager.broadcast()
    return {"player_id": player_id, "name": name}

@app.post("/api/upload/{player_id}")
async def upload_image(player_id: str, file: UploadFile = File(...)):
    if player_id not in game_state["players"]:
        return {"error": "Player not found"}
    
    file_extension = file.filename.split(".")[-1]
    file_name = f"{player_id}_{datetime.now().strftime('%H%M%S')}.{file_extension}"
    file_path = f"uploads/{file_name}"
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    game_state["players"][player_id]["submission"] = f"/uploads/{file_name}"
    await manager.broadcast()
    return {"status": "ok", "path": f"/uploads/{file_name}"}

@app.post("/api/admin/start")
async def start_round(letter: str = Form(...), time_in_seconds: int = Form(...)):
    game_state["status"] = "playing"
    game_state["letter"] = letter
    game_state["time_left"] = time_in_seconds
    
    for p in game_state["players"].values():
        p["submission"] = None
        p["score"] = 0
        
    await manager.broadcast()
    
    async def countdown():
        while game_state["time_left"] > 0:
            await asyncio.sleep(1)
            game_state["time_left"] -= 1
            await manager.broadcast()
        game_state["status"] = "upload_phase"
        await manager.broadcast()
    
    asyncio.create_task(countdown())
    return {"status": "started"}

@app.post("/api/admin/score")
async def submit_scores(scores: dict):
    for pid, score in scores.items():
        if pid in game_state["players"]:
            game_state["players"][pid]["score"] = int(score)
    game_state["status"] = "scoring"
    await manager.broadcast()
    return {"status": "ok"}

@app.post("/api/admin/reset")
async def reset_game():
    game_state["status"] = "waiting"
    game_state["letter"] = ""
    game_state["time_left"] = 0
    for p in game_state["players"].values():
        p["submission"] = None
    await manager.broadcast()
    return {"status": "ok"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
