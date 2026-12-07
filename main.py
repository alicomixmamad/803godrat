from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
import uvicorn, uuid, asyncio
from typing import List

app = FastAPI()
templates = Jinja2Templates(directory="templates")

QUESTIONS = [
    "نام", "شهرت", "شهر", "کشور", "حیوان", 
    "میوه", "رنگ", "ماشین", "غذا", "اشیا", "شغل"
]

game_state = {
    "status": "waiting",  # waiting, playing, scoring, results
    "letter": "",
    "time_left": 0,
    "round": 1,
    "players": {}, 
}

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="player.html", context={})

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html", context={})

@app.get("/api/state")
async def get_state():
    return JSONResponse({
        "status": game_state["status"],
        "letter": game_state["letter"],
        "time_left": game_state["time_left"],
        "round": game_state["round"],
        "questions": QUESTIONS,
        "players": [
            {"id": pid, "name": p["name"], "answers": p["answers"], "scores": p["scores"], "score": p["score"], "total_score": p["total_score"]}
            for pid, p in game_state["players"].items()
        ]
    })

@app.post("/api/join")
async def join_game(name: str = Form(...)):
    player_id = str(uuid.uuid4())
    empty_answers = {q: "" for q in QUESTIONS}
    empty_scores = {q: 0 for q in QUESTIONS}
    game_state["players"][player_id] = {
        "name": name, 
        "answers": empty_answers, 
        "scores": empty_scores, 
        "score": 0,
        "total_score": 0 # امتیاز کل در تمام دورها
    }
    return {"player_id": player_id, "name": name}

@app.post("/api/submit_answer/{player_id}")
async def submit_answer(player_id: str, question: str = Form(...), answer: str = Form(...)):
    if player_id in game_state["players"]:
        game_state["players"][player_id]["answers"][question] = answer
    return {"status": "ok"}

@app.post("/api/admin/start")
async def start_round(letter: str = Form(...), time_in_seconds: int = Form(...)):
    game_state["status"] = "playing"
    game_state["letter"] = letter
    game_state["time_left"] = time_in_seconds
    
    for p in game_state["players"].values():
        p["answers"] = {q: "" for q in QUESTIONS}
        p["scores"] = {q: 0 for q in QUESTIONS}
        p["score"] = 0 # امتیاز این دور صفر می‌شود، ولی total_score دست نمی‌خورد
        
    async def countdown():
        while game_state["time_left"] > 0:
            await asyncio.sleep(1)
            game_state["time_left"] -= 1
        game_state["status"] = "scoring"
    
    asyncio.create_task(countdown())
    return {"status": "started"}

# --- سیستم امتیازدهی هوشمند (خودکار) ---
@app.post("/api/admin/auto_score")
async def auto_score():
    letter = game_state["letter"].strip().lower()
    if not letter: return {"status": "error"}
    
    players = game_state["players"]
    if not players: return {"status": "ok"}
    
    for q in QUESTIONS:
        # جمع‌آوری پاسخ‌های این سوال از همه بازیکنان
        answers_for_q = [players[pid]["answers"].get(q, "").strip() for pid in players]
        
        for pid, p in players.items():
            ans = p["answers"].get(q, "").strip()
            if not ans:
                score = 0
            elif not ans.lower().startswith(letter):
                score = 0
            else:
                # اگر کلمه با حرف شروع شود، بررسی می‌کنیم که تکراری است یا نه
                same_answers = [a for a in answers_for_q if a.lower() == ans.lower() and a != ""]
                if len(same_answers) > 1:
                    score = 5 # تکراری
                else:
                    score = 10 # یکتا و درست
                    
            p["scores"][q] = score
            p["score"] = sum(p["scores"].values())
    return {"status": "ok"}

@app.post("/api/admin/score_word")
async def score_word(player_id: str = Form(...), question: str = Form(...), score: int = Form(...)):
    if player_id in game_state["players"]:
        game_state["players"][player_id]["scores"][question] = score
        total = sum(game_state["players"][player_id]["scores"].values())
        game_state["players"][player_id]["score"] = total
    return {"status": "ok"}

@app.post("/api/admin/finish_scoring")
async def finish_scoring():
    # اضافه کردن امتیاز این دور به امتیاز کل
    for p in game_state["players"].values():
        p["total_score"] += p["score"]
    game_state["status"] = "results"
    return {"status": "ok"}

@app.post("/api/admin/next_round")
async def next_round():
    game_state["round"] += 1
    game_state["status"] = "waiting"
    return {"status": "ok"}

@app.post("/api/admin/remove_player/{player_id}")
async def remove_player(player_id: str):
    if player_id in game_state["players"]:
        del game_state["players"][player_id]
    return {"status": "ok"}

@app.post("/api/admin/reset")
async def reset_game():
    game_state["status"] = "waiting"
    game_state["letter"] = ""
    game_state["time_left"] = 0
    game_state["round"] = 1
    game_state["players"] = {}
    return {"status": "ok"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
