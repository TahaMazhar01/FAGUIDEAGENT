const $ = id => document.getElementById(id);
const markdown = window.markdownit({html: false, breaks: true, linkify: true}).disable("image");
markdown.renderer.rules.table_open = () => '<div class="table-scroll"><table>';
markdown.renderer.rules.table_close = () => '</table></div>';

const token = new URLSearchParams(location.hash.slice(1)).get("setup");
if (token) {
  history.replaceState(null, "", location.pathname);
  $("gate-title").textContent = "Set up your team lead login";
  $("gate-copy").textContent = "Choose the username and password you will use for this dashboard.";
  $("login-button").textContent = "Create team lead login";
  $("password").minLength = 12;
  $("password").autocomplete = "new-password";
}
let user, active, page = 0, busy = false, opening = false, view = 0;

function setOpening(value) {
  opening = value;
  $("send").disabled = $("question").disabled = $("mode").disabled = opening || busy;
}

async function api(action, data = {}) {
  const res = await fetch("/api/dashboard", {method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({action, ...data})});
  const result = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && user) showLogin();
    throw Object.assign(new Error(result.error || "The dashboard could not respond. Please try again."), {status:res.status});
  }
  return result;
}

function showLogin() {
  user = active = null;
  setOpening(false);
  view++;
  $("dashboard").hidden = true;
  $("gate").hidden = false;
  $("accounts").close();
  $("chat").replaceChildren();
  $("threads").replaceChildren();
  $("question").value = "";
  $("trainee-form").reset();
  $("password").value = "";
}

const mobileLayout = matchMedia("(max-width: 700px)");
const sidebarButton = $("sidebar-toggle");
function syncSidebarButton() {
  const classes = $("dashboard").classList;
  const open = mobileLayout.matches ? classes.contains("menu-open") : !classes.contains("sidebar-collapsed");
  sidebarButton.setAttribute("aria-expanded", String(open));
  sidebarButton.title = open ? "Hide sidebar" : "Show sidebar";
  sidebarButton.setAttribute("aria-label", sidebarButton.title);
}
function setMenu(open) {
  $("dashboard").classList.toggle("menu-open",open);
  syncSidebarButton();
}
sidebarButton.onclick = () => {
  $("dashboard").classList.toggle(mobileLayout.matches ? "menu-open" : "sidebar-collapsed");
  syncSidebarButton();
};
mobileLayout.addEventListener("change", () => setMenu(false));
syncSidebarButton();

function bubble(label, text, style, ai = false) {
  const box = document.createElement("article");
  box.className = "turn " + style;
  const name = document.createElement("strong");
  name.textContent = label;
  box.append(name);
  if (ai) {
    const body = document.createElement("div");
    body.className = "answer";
    body.innerHTML = markdown.render(text);
    box.append(body);
  } else {
    box.append(document.createTextNode(text));
  }
  $("chat").append(box);
  return box;
}

function display(chat) {
  const appendOnly = chat.afterRevision !== undefined;
  let turns = chat.turns;
  if (appendOnly) {
    if (active?.id !== chat.id || active.revision < chat.afterRevision)
      throw new Error("Refresh the chat to see the latest reply.");
    if (active.revision >= chat.revision) return;
    turns = turns.slice(active.revision - chat.afterRevision);
    active = {...chat, turns:active.turns.concat(turns)};
  } else {
    active = chat;
  }
  $("title").textContent = chat.title || "New conversation";
  $("owner").textContent = chat.owner ? "Started by " + chat.owner : "";
  if (!appendOnly) $("chat").replaceChildren();
  for (const turn of turns) {
    const note = turn.answer === null;
    const who = turn.author === user.username ? "You" : turn.author;
    bubble(who + (turn.role === "lead" ? " · Team lead" : ""),turn.text,note ? "lead-note" : "user");
    if (!note) bubble("Bali Agent",turn.answer,"assistant",true);
  }
  $("chat").scrollTop = $("chat").scrollHeight;
  document.querySelectorAll(".thread").forEach(el => el.classList.toggle("active",el.dataset.id === chat.id));
}

function newChat() {
  view++;
  setOpening(false);
  $("question").value = $("status").textContent = "";
  $("mode").value = "ask";
  display({id:crypto.randomUUID(),revision:0,turns:[]});
  setMenu(false);
}

async function selectChat(id) {
  if (busy) return;
  const ticket = ++view;
  setOpening(true);
  $("status").textContent = "Opening chat…";
  try {
    const chat = await api("read",{id});
    if (ticket !== view || !user || busy) return;
    $("question").value = $("status").textContent = "";
    $("mode").value = "ask";
    display(chat);
    setMenu(false);
  } catch (e) {
    if (ticket === view) $("status").textContent = e.message;
  } finally {
    if (ticket === view) setOpening(false);
  }
}

let latestRefresh = 0;
async function refresh() {
  const generation = ++latestRefresh;
  const ticket = view, wantedPage = page;
  const data = await api("list",{page});
  if (generation !== latestRefresh || ticket !== view || wantedPage !== page) return;
  user = data;
  $("member").textContent = data.username;
  const lead = data.role === "lead";
  $("role").textContent = lead ? "Team lead" : "Trainee";
  $("list-title").textContent = lead ? "Team chats" : "My chats";
  $("add-user").hidden = $("mode").hidden = !lead;
  $("threads").replaceChildren();
  if (!data.chats.length) $("threads").textContent = "No saved chats yet.";
  for (const chat of data.chats) {
    const button = document.createElement("button");
    button.className = "thread";
    button.dataset.id = chat.id;
    button.classList.toggle("active", chat.id === active?.id);
    const title = document.createElement("span"), owner = document.createElement("small");
    title.textContent = chat.title;
    owner.textContent = chat.owner;
    button.append(title,owner);
    button.onclick = () => selectChat(chat.id);
    $("threads").append(button);
  }
  $("pages").hidden = page === 0 && !data.more;
  $("prev").disabled = page === 0;
  $("next").disabled = !data.more;
  const listed = data.chats.find(chat => chat.id === active?.id);
  if (active?.revision && !busy && !$("chat").querySelector(".failed-send") && (!listed || listed.revision > active.revision)) {
    const id = active.id, chat = await api("read",{id});
    if (generation === latestRefresh && ticket === view && !busy && active?.id === id && chat.revision > active.revision) display(chat);
  }
}

async function enter() {
  page = 0;
  await refresh();
  $("gate").hidden = true;
  $("dashboard").hidden = false;
  newChat();
}
function update() {
  if (user && !busy) refresh().catch(e => { $("status").textContent = e.message; });
}
$("refresh").onclick = update;
window.addEventListener("focus",update);
setInterval(() => { if (!document.hidden) update(); },30000);
$("prev").onclick = () => { page--; update(); };
$("next").onclick = () => { page++; update(); };
$("new-chat").onclick = newChat;
$("logout").onclick = async () => {
  try { await api("logout"); location.replace(location.pathname); }
  catch (e) { $("status").textContent = e.message; }
};
$("login").onsubmit = async e => {
  e.preventDefault();
  $("login-button").disabled = true;
  try {
    await api(token ? "setup" : "login",{token,username:$("username").value,password:$("password").value});
    $("password").value = "";
    if (token) location.replace(location.pathname);
    else await enter();
  } catch (err) { $("login-msg").textContent = err.message; }
  finally { $("login-button").disabled = false; }
};
$("add-user").onclick = () => {
  $("trainee-form").reset();
  $("account-msg").textContent = "";
  $("accounts").showModal();
};
$("close").onclick = () => $("accounts").close();
$("trainee-form").onsubmit = async e => {
  e.preventDefault();
  const submit = e.submitter;
  submit.disabled = true;
  try {
    const username = $("new-user").value;
    await api("createTrainee",{username,password:$("new-password").value});
    $("trainee-form").reset();
    $("account-msg").textContent = "Login created for " + username + ".";
  } catch (err) { $("account-msg").textContent = err.message; }
  finally { submit.disabled = false; }
};

function closeSkills() {
  $("skills-menu").hidden = true;
}
function chooseResearch() {
  $("question").value = "/research ";
  closeSkills();
  $("question").focus();
}
$("choose-research").onclick = chooseResearch;
$("question").oninput = () => {
  const text = $("question").value.toLowerCase();
  $("skills-menu").hidden = $("mode").value === "reply" || !text.startsWith("/") ||
    !["/research", "/resarch"].some(command => command.startsWith(text) && command !== text);
};
$("composer").addEventListener("focusout", e => {
  if (!$("composer").contains(e.relatedTarget)) closeSkills();
});
$("mode").addEventListener("change", closeSkills);
$("question").onkeydown = e => {
  if (!$("skills-menu").hidden && !e.isComposing) {
    if (e.key === "Escape") { closeSkills(); return; }
    if (["Enter","Tab","ArrowDown"].includes(e.key) && !e.shiftKey) {
      e.preventDefault();
      if (e.key === "ArrowDown") $("choose-research").focus();
      else chooseResearch();
      return;
    }
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!busy && !opening) $("composer").requestSubmit($("send"));
  }
};
$("composer").onsubmit = e => {
  e.preventDefault();
  const text = $("question").value.trim(), mode = $("mode").value;
  if (busy || opening || !text || !active) return;
  closeSkills();
  const request = {id:active.id,revision:active.revision,requestId:crypto.randomUUID(),text,mode,incremental:true};
  const pending = bubble(user.role === "lead" ? "You · Team lead" : "You",text,mode === "reply" ? "lead-note" : "user");
  $("question").value = "";
  sendTurn(request, pending);
};
async function sendTurn(request, pending) {
  if (busy || opening || active?.id !== request.id) return;
  view++;
  pending.querySelector(".failed-send")?.remove();
  busy = $("send").disabled = $("new-chat").disabled = $("question").disabled = $("mode").disabled = true;
  $("chat").append(pending);
  $("chat").scrollTop = $("chat").scrollHeight;
  $("status").textContent = request.mode === "reply" ? "Sending…" : "Bali Agent is replying…";
  try {
    const chat = await api("send",request);
    pending.remove();
    display(chat);
    $("status").textContent = "";
    page = 0;
  } catch (err) {
    if (!user) { $("login-msg").textContent = err.message; return; }
    $("status").textContent = "";
    if (err.status === 409) {
      try { display(await api("read",{id:request.id})); }
      catch (readError) { $("status").textContent = readError.message; }
    }
    const failure = document.createElement("div");
    failure.className = "failed-send";
    failure.setAttribute("role","status");
    failure.append(document.createTextNode(err.message + " "));
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Retry";
    button.onclick = () => sendTurn({...request,revision:active.revision},pending);
    failure.append(button);
    pending.append(failure);
    $("chat").append(pending);
    $("chat").scrollTop = $("chat").scrollHeight;
    return;
  } finally {
    busy = $("send").disabled = $("new-chat").disabled = $("question").disabled = $("mode").disabled = false;
    $("question").focus();
  }
  if (user) update();
}
if (!token) enter().catch(e => { if (e.status !== 401) $("login-msg").textContent = e.message; });
