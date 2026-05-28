const STORAGE_KEY = "liarInsectsRoomSession";
const POLL_INTERVAL = 1500;
const phaseCopy = {
  lobby: ["等待玩家", "四位玩家到齊後，由房主開始遊戲。"],
  awaiting_draw: ["等待抽牌", "本回合描述者可以抽取一張昆蟲牌。"],
  drawn: ["等待宣稱", "描述者選擇要向判斷者宣稱的昆蟲。"],
  claimed: ["相信或質疑", "本回合判斷者決定是否相信這項宣稱。"],
  finished: ["遊戲結束", "分數最低的玩家獲勝。"],
};

const elements = Object.fromEntries(
  [
    "entryScreen", "gameScreen", "nameInput", "roomInput", "createBtn", "joinBtn", "entryError",
    "roomCode", "identityText", "leaveBtn", "roundText", "roundBar", "describerText", "guesserText",
    "cardFace", "cardEmoji", "cardName", "cardHint", "claimText", "phaseTitle", "phaseHelp",
    "actions", "resultText", "actionError", "players", "logList", "cardReference",
  ].map((id) => [id, document.getElementById(id)]),
);

let session = loadSession();
let state = null;
let poller = null;

function loadSession() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || null;
  } catch (_) {
    return null;
  }
}

function storeSession(nextSession) {
  session = nextSession;
  if (session) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  } else {
    localStorage.removeItem(STORAGE_KEY);
  }
}

async function request(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (session?.token) headers.Authorization = `Bearer ${session.token}`;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "連線失敗，請稍後再試。");
  return data;
}

function member(pid) {
  return state.players.find((player) => player.pid === pid);
}

function memberName(pid) {
  const player = member(pid);
  return player ? player.name : "-";
}

function cardMeta(name) {
  return state.cards.find((card) => card.name === name);
}

function button(label, onClick, className = "") {
  const item = document.createElement("button");
  item.type = "button";
  item.className = className;
  item.textContent = label;
  item.addEventListener("click", onClick);
  return item;
}

async function createRoom() {
  await enterRoom("/api/rooms");
}

async function joinRoom() {
  const code = elements.roomInput.value.trim().toUpperCase();
  if (!code) {
    elements.entryError.textContent = "請輸入房號。";
    return;
  }
  await enterRoom(`/api/rooms/${encodeURIComponent(code)}/join`);
}

async function enterRoom(path) {
  elements.entryError.textContent = "";
  const name = elements.nameInput.value.trim();
  try {
    const result = await request(path, { method: "POST", body: JSON.stringify({ name }) });
    storeSession({ roomId: result.roomId, token: result.token, name });
    showGame(result.state);
  } catch (error) {
    elements.entryError.textContent = error.message;
  }
}

async function act(action, payload = {}) {
  elements.actionError.textContent = "";
  try {
    const nextState = await request(`/api/rooms/${session.roomId}/${action}`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    render(nextState);
  } catch (error) {
    elements.actionError.textContent = error.message;
    await refresh();
  }
}

async function refresh() {
  if (!session) return;
  try {
    const nextState = await request(`/api/rooms/${session.roomId}/state`);
    showGame(nextState);
  } catch (error) {
    stopPolling();
    storeSession(null);
    elements.gameScreen.classList.add("hidden");
    elements.entryScreen.classList.remove("hidden");
    elements.entryError.textContent = error.message;
  }
}

function showGame(nextState) {
  elements.entryScreen.classList.add("hidden");
  elements.gameScreen.classList.remove("hidden");
  render(nextState);
  startPolling();
}

function render(nextState) {
  state = nextState;
  const [title, help] = phaseCopy[state.phase] || phaseCopy.lobby;
  elements.roomCode.textContent = `房號 ${state.roomId}`;
  elements.identityText.textContent = `${state.viewer.name}${state.viewer.isHost ? "（房主）" : ""}`;
  elements.phaseTitle.textContent = title;
  elements.phaseHelp.textContent = help;
  elements.roundText.textContent = state.phase === "lobby"
    ? `玩家 ${state.players.length} / ${state.requiredPlayers}`
    : `回合 ${Math.min(state.round, state.totalRounds)} / ${state.totalRounds}`;
  elements.roundBar.style.width = state.phase === "lobby"
    ? `${state.players.length / state.requiredPlayers * 100}%`
    : `${Math.min(state.round, state.totalRounds) / state.totalRounds * 100}%`;
  elements.describerText.textContent = memberName(state.describerId);
  elements.guesserText.textContent = memberName(state.guesserId);
  elements.claimText.textContent = state.claim || "尚未宣稱";
  renderCard();
  renderActions();
  renderPlayers();
  renderLog();
  renderReference();
  renderResult();
}

function renderCard() {
  const shownCard = state.actualCard ? cardMeta(state.actualCard) : null;
  elements.cardFace.classList.toggle("hidden-card", !shownCard);
  elements.cardEmoji.textContent = shownCard ? shownCard.emoji : "?";
  elements.cardName.textContent = shownCard ? shownCard.name : "隱藏卡牌";
  elements.cardHint.textContent = shownCard
    ? `${shownCard.hint}；點數 ${shownCard.score}`
    : "只有本回合描述者能看到抽到的真實卡。";
}

function renderActions() {
  elements.actions.replaceChildren();
  if (state.permissions.canStart) {
    elements.actions.append(button("開始遊戲", () => act("start")));
    return;
  }
  if (state.permissions.canDraw) {
    elements.actions.append(button("抽牌", () => act("draw")));
    return;
  }
  if (state.permissions.canClaim) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", "選擇宣稱的昆蟲");
    state.cards.forEach((card) => select.add(new Option(card.name, card.name)));
    elements.actions.append(select, button("送出宣稱", () => act("claim", { claim: select.value })));
    return;
  }
  if (state.permissions.canGuess) {
    elements.actions.append(
      button("相信", () => act("guess", { believe: true })),
      button("質疑", () => act("guess", { believe: false }), "secondary"),
    );
    return;
  }
  const waiting = document.createElement("p");
  waiting.className = "waiting";
  waiting.textContent = state.phase === "lobby"
    ? "等待房主開始"
    : state.phase === "finished" ? "本局已完成" : "等待目前玩家操作";
  elements.actions.append(waiting);
}

function renderPlayers() {
  elements.players.replaceChildren();
  const winnerIds = new Set(state.winners);
  state.players.forEach((player) => {
    const item = document.createElement("article");
    item.className = `player-card${winnerIds.has(player.pid) ? " won" : ""}`;
    const header = document.createElement("div");
    header.className = "player-head";
    const title = document.createElement("strong");
    title.textContent = `${player.name}${player.pid === state.viewer.pid ? "（你）" : ""}${player.isHost ? " · 房主" : ""}`;
    const summary = document.createElement("span");
    summary.className = "score-pill";
    summary.textContent = player.score === undefined ? `${player.cardCount} 張` : `${player.score} 分`;
    header.append(title, summary);
    const tags = document.createElement("div");
    tags.className = "card-tags";
    if (player.hand) {
      const hand = player.hand.length ? player.hand : ["尚無手牌"];
      hand.forEach((name) => {
        const tag = document.createElement("span");
        tag.className = "tag";
        tag.textContent = name;
        tags.append(tag);
      });
    } else {
      const tag = document.createElement("span");
      tag.className = "tag private";
      tag.textContent = "手牌保密";
      tags.append(tag);
    }
    item.append(header, tags);
    elements.players.append(item);
  });
}

function renderLog() {
  elements.logList.replaceChildren();
  state.log.slice().reverse().forEach((entry) => {
    const item = document.createElement("li");
    item.textContent = entry;
    elements.logList.append(item);
  });
}

function renderReference() {
  elements.cardReference.replaceChildren();
  state.cards.forEach((card) => {
    const item = document.createElement("div");
    item.className = "ref-card";
    const emoji = document.createElement("span");
    emoji.textContent = card.emoji;
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = card.name;
    const score = document.createElement("small");
    score.textContent = `${card.score} 分`;
    info.append(name, score);
    item.append(emoji, info);
    elements.cardReference.append(item);
  });
}

function renderResult() {
  elements.resultText.textContent = state.lastResult
    ? `${state.lastResult.message} 真實卡為「${state.lastResult.actualCard}」。`
    : "";
}

function startPolling() {
  if (poller) return;
  poller = window.setInterval(refresh, POLL_INTERVAL);
}

function stopPolling() {
  if (poller) window.clearInterval(poller);
  poller = null;
}

elements.createBtn.addEventListener("click", createRoom);
elements.joinBtn.addEventListener("click", joinRoom);
elements.roomInput.addEventListener("input", () => {
  elements.roomInput.value = elements.roomInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
});
elements.leaveBtn.addEventListener("click", () => {
  stopPolling();
  storeSession(null);
  state = null;
  elements.gameScreen.classList.add("hidden");
  elements.entryScreen.classList.remove("hidden");
  elements.entryError.textContent = "";
});

if (session?.roomId && session?.token) {
  elements.nameInput.value = session.name || "";
  refresh();
}
