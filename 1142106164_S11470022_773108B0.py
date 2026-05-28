import random

# ===== 卡牌與分數 =====
CARD_TYPES = {
    "螞蟻": 1,
    "蟑螂": 2,
    "蒼蠅": 1,
    "糞金龜": 2,
    "蜈蚣": 3,
    "蝴蝶": 1,
    "蜘蛛": 2,
    "毛毛蟲": 1
}

CARD_LIST = list(CARD_TYPES.keys())

# ===== 玩家類 =====
class Player:
    def __init__(self, pid):
        self.pid = pid
        self.cards = []

    def score(self):
        return sum(CARD_TYPES[c] for c in self.cards)

# ===== 顯示分數 =====
def show_scores(players):
    print("\n目前積分：")
    for p in players:
        print(f"玩家{p.pid}：{p.score()} 分（{p.cards}）")

# ===== 主遊戲 =====
def play_game():
    print("===== 遊戲開始 =====")

    # 建立4位玩家
    players = [Player(i+1) for i in range(4)]

    total_rounds = 5

    for round_num in range(1, total_rounds + 1):
        print(f"\n===== 第 {round_num} 回合 =====")

        # 決定描述者與猜測者
        describer = players[(round_num - 1) % 4]
        guesser = players[(round_num) % 4]

        print(f"👉 本回合玩家：描述者=玩家{describer.pid}，猜測者=玩家{guesser.pid}")

        show_scores(players)

        input("\n請抽取卡牌（按 Enter）...")
        card = random.choice(CARD_LIST)

        print(f"您所抽到的卡牌是：{card}")

        # 描述者選擇
        while True:
            choice = input("請描述者選擇（1=誠實 / 2=說謊）：")
            if choice in ["1", "2"]:
                break

        if choice == "1":
            claim = card
            print(f"描述者說：「這是{claim}」")
        else:
            fake_choices = [c for c in CARD_LIST if c != card]
            claim = random.choice(fake_choices)
            print(f"描述者說：「這是{claim}」")

        # 猜測者
        while True:
            guess = input("請猜測者選擇（1=相信 / 2=不相信）：")
            if guess in ["1", "2"]:
                break

        # 判斷
        is_truth = (claim == card)

        if (guess == "1" and is_truth) or (guess == "2" and not is_truth):
            print("✅ 猜測正確！卡牌給描述者")
            describer.cards.append(card)
        else:
            print("❌ 猜測錯誤！卡牌給猜測者")
            guesser.cards.append(card)

        show_scores(players)

    # ===== 結束 =====
    print("\n===== 遊戲結束 =====")

    # 計算勝者
    winner = min(players, key=lambda p: p.score())

    for p in players:
        print(f"玩家{p.pid} 最終積分：{p.score()}")

    print(f"\n🏆 獲勝玩家為 玩家{winner.pid}，積分：{winner.score()}")

# ===== 執行 =====
if __name__ == "__main__":
    play_game()
