from __future__ import annotations

from app import ROOMS, handle_api


def request(method: str, path: str, payload=None, token=None, expected=200):
    data, status = handle_api(method, path, payload, token)
    assert status == expected, f"{method} {path}: expected {expected}, got {status}: {data}"
    return data


def main() -> None:
    ROOMS.clear()
    created = request("POST", "/api/rooms", {"name": "房主"}, expected=201)
    room_id = created["roomId"]
    tokens = [created["token"]]
    for name in ("玩家二", "玩家三", "玩家四"):
        joined = request("POST", f"/api/rooms/{room_id}/join", {"name": name}, expected=201)
        tokens.append(joined["token"])

    second_room = request("POST", "/api/rooms", {"name": "別房房主"}, expected=201)
    assert second_room["roomId"] != room_id
    assert len(second_room["state"]["players"]) == 1

    request("GET", f"/api/rooms/{room_id}/state", expected=401)
    request("POST", f"/api/rooms/{room_id}/start", token=tokens[1], expected=403)
    request("POST", f"/api/rooms/{room_id}/start", token=tokens[0])
    request("POST", f"/api/rooms/{room_id}/draw", token=tokens[1], expected=403)

    host_drawn = request("POST", f"/api/rooms/{room_id}/draw", token=tokens[0])
    actual_card = host_drawn["actualCard"]
    assert actual_card, "描述者應能看到剛抽到的真實卡"

    outsider_during_draw = request("GET", f"/api/rooms/{room_id}/state", token=tokens[1])
    assert outsider_during_draw["actualCard"] is None, "非描述者不得看到未揭示真卡"
    assert "hand" not in outsider_during_draw["players"][0], "不得回傳其他玩家手牌欄位"

    request("POST", f"/api/rooms/{room_id}/claim", {"claim": actual_card}, tokens[0])
    request("POST", f"/api/rooms/{room_id}/guess", {"believe": True}, tokens[1])

    host_after_round = request("GET", f"/api/rooms/{room_id}/state", token=tokens[0])
    other_after_round = request("GET", f"/api/rooms/{room_id}/state", token=tokens[1])
    assert host_after_round["players"][0]["hand"] == [actual_card]
    assert "hand" not in other_after_round["players"][0], "揭示結果後仍不得讀取他人手牌"
    assert other_after_round["lastResult"]["actualCard"] == actual_card, "已公開的回合結果應可共享"
    print("PASS: rooms, authorization, turn gating, and private-hand filtering")


if __name__ == "__main__":
    main()
