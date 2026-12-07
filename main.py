from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
import uvicorn, uuid, asyncio, random, csv, io
from typing import List

app = FastAPI()
templates = Jinja2Templates(directory="templates")

QUESTIONS = ["نام", "شهرت", "شهر", "کشور", "حیوان", "میوه", "رنگ", "ماشین", "غذا", "اشیا", "شغل"]
PERSIAN_LETTERS = list("آابپتثجچحخدذرزژسشصضطظعغفقکگلمنوهی")

game_state = {
    "status": "waiting", 
    "letter": "",
    "time_left": 0,
    "round": 1,
    "players": {}, 
    "messages": [],
    "muted_players": [],
    "theme": "spring", # تم پیش‌فرض
    "hall_of_fame": {"name": "-", "score": 0} # رکورد تاریخی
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
        "messages": game_state["messages"],
        "muted_players": game_state["muted_players"],
        "theme": game_state["theme"],
        "hall_of_fame": game_state["hall_of_fame"],
        "players": [
            {"id": pid, "name": p["name"], "avatar": p["avatar"], "answers": p["answers"], "scores": p["scores"], "score": p["score"], "total_score": p["total_score"]}
            for pid, p in game_state["players"].items()
        ]
    })

@app.post("/api/join")
async def join_game(name: str = Form(...), avatar: str = Form("👤"), existing_id: str = Form(None)):
    if existing_id and existing_id in game_state["players"]:
        return {"player_id": existing_id, "name": game_state["players"][existing_id]["name"], "avatar": game_state["players"][existing_id]["avatar"]}
        
    player_id = str(uuid.uuid4())
    empty_answers = {q: "" for q in QUESTIONS}
    empty_scores = {q: 0 for q in QUESTIONS}
    game_state["players"][player_id] = {
        "name": name, "avatar": avatar, "answers": empty_answers, 
        "scores": empty_scores, "score": 0, "total_score": 0
    }
    return {"player_id": player_id, "name": name, "avatar": avatar}

@app.post("/api/chat")
async def send_chat(player_id: str = Form(...), message: str = Form(...)):
    if player_id in game_state["muted_players"]:
        return {"status": "muted"}
    if player_id in game_state["players"] and message.strip():
        p = game_state["players"][player_id]
        game_state["messages"].append({
            "id": str(uuid.uuid4()), "sender_id": player_id, 
            "name": p["name"], "avatar": p["avatar"], "text": message.strip()
        })
        if len(game_state["messages"]) > 30:
            game_state["messages"] = game_state["messages"][-30:]
    return {"status": "ok"}

@app.post("/api/admin/delete_msg")
async def delete_msg(msg_id: str = Form(...)):
    game_state["messages"] = [m for m in game_state["messages"] if m["id"] != msg_id]
    return {"status": "ok"}

@app.post("/api/admin/mute_player")
async def mute_player(player_id: str = Form(...)):
    if player_id not in game_state["muted_players"]:
        game_state["muted_players"].append(player_id)
    else:
        game_state["muted_players"].remove(player_id)
    return {"status": "ok"}

@app.post("/api/admin/set_theme")
async def set_theme(theme: str = Form(...)):
    game_state["theme"] = theme
    return {"status": "ok"}

@app.post("/api/submit_answer/{player_id}")
async def submit_answer(player_id: str, question: str = Form(...), answer: str = Form(...)):
    if player_id in game_state["players"]:
        game_state["players"][player_id]["answers"][question] = answer
    return {"status": "ok"}

@app.post("/api/admin/random_letter")
async def random_letter():
    return {"letter": random.choice(PERSIAN_LETTERS)}

@app.post("/api/admin/start")
async def start_round(letter: str = Form(...), time_in_seconds: int = Form(...)):
    game_state["status"] = "playing"
    game_state["letter"] = letter
    game_state["time_left"] = time_in_seconds
    game_state["messages"] = []
    for p in game_state["players"].values():
        p["answers"] = {q: "" for q in QUESTIONS}
        p["scores"] = {q: 0 for q in QUESTIONS}
        p["score"] = 0 
    async def countdown():
        while game_state["time_left"] > 0:
            await asyncio.sleep(1)
            game_state["time_left"] -= 1
        game_state["status"] = "scoring"
    asyncio.create_task(countdown())
    return {"status": "started"}

@app.post("/api/admin/auto_score")
async def auto_score():
    letter = game_state["letter"].strip().lower()
    if not letter: return {"status": "error"}
    players = game_state["players"]
    if not players: return {"status": "ok"}
    for q in QUESTIONS:
        answers_for_q = [players[pid]["answers"].get(q, "").strip() for pid in players]
        for pid, p in players.items():
            ans = p["answers"].get(q, "").strip()
            if not ans: score = 0
            elif not ans.lower().startswith(letter): score = 0
            else:
                same_answers = [a for a in answers_for_q if a.lower() == ans.lower() and a != ""]
                score = 5 if len(same_answers) > 1 else 10
            p["scores"][q] = score
            p["score"] = sum(p["scores"].values())
    return {"status": "ok"}

@app.post("/api/admin/score_word")
async def score_word(player_id: str = Form(...), question: str = Form(...), score: int = Form(...)):
    if player_id in game_state["players"]:
        game_state["players"][player_id]["scores"][question] = score
        game_state["players"][player_id]["score"] = sum(game_state["players"][player_id]["scores"].values())
    return {"status": "ok"}

@app.post("/api/admin/finish_scoring")
async def finish_scoring():
    # آپدیت رکورد تاریخ (تالار مشاهیر)
    for p in game_state["players"].values():
        p["total_score"] += p["score"]
        if p["total_score"] > game_state["hall_of_fame"]["score"]:
            game_state["hall_of_fame"] = {"name": f"{p['avatar']} {p['name']}", "score": p["total_score"]}
            
    game_state["status"] = "results"
    return {"status": "ok"}

@app.post("/api/admin/next_round")
async def next_round():
    game_state["round"] += 1
    game_state["status"] = "waiting"
    game_state["letter"] = ""
    game_state["time_left"] = 0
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
    game_state["messages"] = []
    game_state["muted_players"] = []
    game_state["hall_of_fame"] = {"name": "-", "score": 0}
    return {"status": "ok"}

@app.get("/api/admin/export_csv")
async def export_csv():
    output = io.StringIO()
    output.write('\ufeff')
    writer = csv.writer(output)
    header = ["رتبه", "نام", "آواتار", "امتیاز کل"]
    for q in QUESTIONS: header.append(f"پاسخ {q}")
    writer.writerow(header)
    sorted_players = sorted(game_state["players"].values(), key=lambda x: x["total_score"], reverse=True)
    for i, p in enumerate(sorted_players):
        row = [i+1, p["name"], p["avatar"], p["total_score"]]
        for q in QUESTIONS: row.append(p["answers"].get(q, ""))
        writer.writerow(row)
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=esm_family_results.csv"})

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
