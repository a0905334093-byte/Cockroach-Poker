from __future__ import annotations

import json
import mimetypes
import os
import random
import re
import secrets
import string
import threading
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    from flask import Flask, jsonify, request, send_from_directory
except ImportError:  # The standard-library server remains available without Flask.
    Flask = None


BASE_DIR = Path(__file__).resolve().parent
TOTAL_ROUNDS = 5
REQUIRED_PLAYERS = 4
ROOM_CODE_LENGTH = 5
CARD_TYPES = {
    "蝴蝶": {"score": 1, "emoji": "🦋", "hint": "有美麗翅膀，常在花間飛舞"},
    "蜜蜂": {"score": 2, "emoji": "🐝", "hint": "會採花蜜，也可能螫人"},
    "螞蟻": {"score": 1, "emoji": "🐜", "hint": "成群合作搬運食物"},
    "瓢蟲": {"score": 2, "emoji": "🐞", "hint": "紅色翅膀上常有黑點"},
    "螳螂": {"score": 3, "emoji": "🌿", "hint": "前足像鐮刀，善於埋伏"},
    "蟋蟀": {"score": 1, "emoji": "🎵", "hint": "夜晚常能聽見牠鳴叫"},
    "蜻蜓": {"score": 2, "emoji": "🪽", "hint": "靠近水域，飛行快速"},
    "鍬形蟲": {"score": 1, "emoji": "🪲", "hint": "頭部有像夾子的巨大顎"},
}
CARD_NAMES = tuple(CARD_TYPES)


@dataclass
class Player:
    pid: int
    name: str
    token: str
    hand: list[str] = field(default_factory=list)

    @property
    def score(self) -> int:
        return sum(CARD_TYPES[card]["score"] for card in self.hand)


@dataclass
class Room:
    room_id: str
    host_token: str
    players: list[Player]
    phase: str = "lobby"
    round_number: int = 1
    actual_card: str | None = None
    claim: str | None = None
    last_result: dict[str, Any] | None = None
    log: list[str] = field(default_factory=list)

    @property
    def describer_id(self) -> int | None:
        if self.phase in {"lobby", "finished"}:
            return None
        return ((self.round_number - 1) % len(self.players)) + 1

    @property
    def guesser_id(self) -> int | None:
        if self.phase in {"lobby", "finished"}:
            return None
        return (self.round_number % len(self.players)) + 1

    def player_for_token(self, token: str | None) -> Player:
        player = next((member for member in self.players if secrets.compare_digest(member.token, token or "")), None)
        if player is None:
            raise ApiError("無效的玩家 token，請重新加入房間。", HTTPStatus.UNAUTHORIZED)
        return player

    def start(self, actor: Player) -> None:
        self._require_host(actor)
        self._require_phase("lobby")
        if len(self.players) != REQUIRED_PLAYERS:
            raise ApiError(f"需有 {REQUIRED_PLAYERS} 位玩家才能開始。")
        self.phase = "awaiting_draw"
        self.log.append(f"房主 {actor.name} 開始遊戲。")

    def draw(self, actor: Player) -> None:
        self._require_phase("awaiting_draw")
        self._require_role(actor, self.describer_id, "只有本回合描述者可以抽牌。")
        self.actual_card = random.choice(CARD_NAMES)
        self.claim = None
        self.last_result = None
        self.phase = "drawn"
        self.log.append(f"第 {self.round_number} 回合：{actor.name} 已抽牌，正在宣稱。")

    def make_claim(self, actor: Player, claim: str) -> None:
        self._require_phase("drawn")
        self._require_role(actor, self.describer_id, "只有本回合描述者可以宣稱。")
        if claim not in CARD_TYPES:
            raise ApiError("宣稱的昆蟲卡不存在。")
        self.claim = claim
        self.phase = "claimed"
        self.log.append(f"{actor.name} 宣稱這張牌是「{claim}」。")

    def resolve_guess(self, actor: Player, believe: bool) -> None:
        self._require_phase("claimed")
        self._require_role(actor, self.guesser_id, "只有本回合判斷者可以相信或質疑。")
        if not self.actual_card or not self.claim:
            raise ApiError("此回合尚未完成抽牌與宣稱。")

        is_truth = self.actual_card == self.claim
        correct = believe == is_truth
        receiver_id = self.describer_id if correct else self.guesser_id
        receiver = self.players[receiver_id - 1]
        receiver.hand.append(self.actual_card)
        action = "相信" if believe else "質疑"
        result_message = f"{actor.name} 選擇{action}並判斷{'正確' if correct else '錯誤'}；{receiver.name} 收下牌。"
        self.last_result = {
            "actualCard": self.actual_card,
            "claim": self.claim,
            "isTruth": is_truth,
            "believe": believe,
            "guessedCorrectly": correct,
            "receiverId": receiver_id,
            "message": result_message,
        }
        self.log.append(f"{result_message} 真實卡為「{self.actual_card}」。")
        self.actual_card = None
        self.claim = None

        if self.round_number >= TOTAL_ROUNDS:
            self.phase = "finished"
            names = "、".join(self.players[pid - 1].name for pid in self.winner_ids())
            self.log.append(f"遊戲結束，最低分獲勝：{names}。")
        else:
            self.round_number += 1
            self.phase = "awaiting_draw"

    def state_for(self, viewer: Player) -> dict[str, Any]:
        can_see_drawn_card = (
            viewer.pid == self.describer_id
            and self.phase in {"drawn", "claimed"}
            and self.actual_card is not None
        )
        finished = self.phase == "finished"
        players: list[dict[str, Any]] = []
        for player in self.players:
            item: dict[str, Any] = {
                "pid": player.pid,
                "name": player.name,
                "cardCount": len(player.hand),
                "isHost": secrets.compare_digest(player.token, self.host_token),
            }
            if player.pid == viewer.pid:
                item["hand"] = list(player.hand)
                item["score"] = player.score
            elif finished:
                item["score"] = player.score
            players.append(item)

        return {
            "roomId": self.room_id,
            "phase": self.phase,
            "round": self.round_number,
            "totalRounds": TOTAL_ROUNDS,
            "requiredPlayers": REQUIRED_PLAYERS,
            "viewer": {
                "pid": viewer.pid,
                "name": viewer.name,
                "isHost": secrets.compare_digest(viewer.token, self.host_token),
            },
            "describerId": self.describer_id,
            "guesserId": self.guesser_id,
            "actualCard": self.actual_card if can_see_drawn_card else None,
            "claim": self.claim,
            "lastResult": self.last_result,
            "players": players,
            "winners": self.winner_ids() if finished else [],
            "cards": [{"name": name, **data} for name, data in CARD_TYPES.items()],
            "log": self.log[-16:],
            "permissions": {
                "canStart": self.phase == "lobby"
                and viewer.token == self.host_token
                and len(self.players) == REQUIRED_PLAYERS,
                "canDraw": self.phase == "awaiting_draw" and viewer.pid == self.describer_id,
                "canClaim": self.phase == "drawn" and viewer.pid == self.describer_id,
                "canGuess": self.phase == "claimed" and viewer.pid == self.guesser_id,
            },
        }

    def winner_ids(self) -> list[int]:
        lowest = min(player.score for player in self.players)
        return [player.pid for player in self.players if player.score == lowest]

    def _require_host(self, actor: Player) -> None:
        if not secrets.compare_digest(actor.token, self.host_token):
            raise ApiError("只有房主可以開始遊戲。", HTTPStatus.FORBIDDEN)

    def _require_phase(self, expected: str) -> None:
        if self.phase != expected:
            raise ApiError(f"目前階段不可執行此操作（目前為 {self.phase}）。", HTTPStatus.CONFLICT)

    @staticmethod
    def _require_role(actor: Player, role_id: int | None, message: str) -> None:
        if actor.pid != role_id:
            raise ApiError(message, HTTPStatus.FORBIDDEN)


class ApiError(Exception):
    def __init__(self, message: str, status: HTTPStatus = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.status = status


ROOMS: dict[str, Room] = {}
ROOMS_LOCK = threading.RLock()


def _player_name(raw: Any) -> str:
    name = str(raw or "").strip()
    if not name:
        raise ApiError("請輸入玩家名稱。")
    return name[:16]


def _new_room_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    while True:
        room_id = "".join(secrets.choice(alphabet) for _ in range(ROOM_CODE_LENGTH))
        if room_id not in ROOMS:
            return room_id


def _room(room_id: str) -> Room:
    room = ROOMS.get(room_id.upper())
    if room is None:
        raise ApiError("找不到此房間。", HTTPStatus.NOT_FOUND)
    return room


def _make_player(pid: int, name: str) -> Player:
    return Player(pid=pid, name=name, token=secrets.token_urlsafe(24))


def handle_api(
    method: str, path: str, payload: dict[str, Any] | None = None, token: str | None = None
) -> tuple[dict[str, Any], int]:
    payload = payload or {}
    try:
        with ROOMS_LOCK:
            if method == "POST" and path == "/api/rooms":
                host = _make_player(1, _player_name(payload.get("name")))
                room = Room(room_id=_new_room_code(), host_token=host.token, players=[host])
                room.log.append(f"{host.name} 建立房間，等待玩家加入。")
                ROOMS[room.room_id] = room
                return {"roomId": room.room_id, "token": host.token, "state": room.state_for(host)}, HTTPStatus.CREATED

            match = re.fullmatch(r"/api/rooms/([A-Za-z0-9]{5})(?:/(join|state|start|draw|claim|guess))?", path)
            if not match:
                raise ApiError("找不到此 API。", HTTPStatus.NOT_FOUND)
            room = _room(match.group(1))
            action = match.group(2)

            if method == "POST" and action == "join":
                room._require_phase("lobby")
                if len(room.players) >= REQUIRED_PLAYERS:
                    raise ApiError("房間已滿。", HTTPStatus.CONFLICT)
                player = _make_player(len(room.players) + 1, _player_name(payload.get("name")))
                room.players.append(player)
                room.log.append(f"{player.name} 加入房間。")
                return {"roomId": room.room_id, "token": player.token, "state": room.state_for(player)}, HTTPStatus.CREATED

            player = room.player_for_token(token)
            if method == "GET" and action == "state":
                return room.state_for(player), HTTPStatus.OK
            if method != "POST":
                raise ApiError("不支援此請求方式。", HTTPStatus.METHOD_NOT_ALLOWED)
            if action == "start":
                room.start(player)
            elif action == "draw":
                room.draw(player)
            elif action == "claim":
                room.make_claim(player, str(payload.get("claim") or ""))
            elif action == "guess":
                if not isinstance(payload.get("believe"), bool):
                    raise ApiError("請選擇相信或質疑。")
                room.resolve_guess(player, payload["believe"])
            else:
                raise ApiError("找不到此 API。", HTTPStatus.NOT_FOUND)
            return room.state_for(player), HTTPStatus.OK
    except ApiError as exc:
        return {"error": str(exc)}, exc.status


def _bearer_token(headers: Any) -> str | None:
    authorization = headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        return authorization[7:].strip()
    return headers.get("X-Player-Token")


def create_flask_app():
    if Flask is None:
        return None
    app = Flask(__name__, static_folder=None)

    @app.get("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.get("/<path:filename>")
    def static_file(filename: str):
        return send_from_directory(BASE_DIR, filename)

    @app.route("/api/rooms", methods=["POST"])
    @app.route("/api/rooms/<room_id>/<action>", methods=["GET", "POST"])
    def api(room_id: str | None = None, action: str | None = None):
        path = "/api/rooms" if room_id is None else f"/api/rooms/{room_id}/{action}"
        data, status = handle_api(
            request.method,
            path,
            request.get_json(silent=True) or {},
            _bearer_token(request.headers),
        )
        return jsonify(data), status

    return app


class StandardLibraryHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._send_json(*handle_api("GET", parsed.path, token=_bearer_token(self.headers)))
            return
        filename = "index.html" if parsed.path == "/" else parsed.path.lstrip("/")
        target = (BASE_DIR / filename).resolve()
        if BASE_DIR not in target.parents and target != BASE_DIR or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {}
        path = urlparse(self.path).path
        self._send_json(*handle_api("POST", path, payload, _bearer_token(self.headers)))

    def _send_json(self, data: dict[str, Any], status: int) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    flask_app = create_flask_app()
    if flask_app is not None:
        flask_app.run(host="0.0.0.0", port=port, debug=False)
    else:
        print(f"Server running at http://127.0.0.1:{port}")
        ThreadingHTTPServer(("0.0.0.0", port), StandardLibraryHandler).serve_forever()
