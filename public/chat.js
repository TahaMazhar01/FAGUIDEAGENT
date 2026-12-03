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
let user, active, page = 0, busy = false, retry = null, view = 0;

async function api(action, data = {}) {
  const res = await fetch("/api/dashboard", {method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify({action, ...data})});
  const result = await res.json();
  if (!res.ok) {
    if (res.status === 401 && user) showLogin();
    throw Object.assign(new Error(result.error || "Request failed."), {status:res.status});
  }
  return result;
}

function showLogin() {
  user = active = retry = null;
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

function setMenu(open) {
  $("dashboard").classList.toggle("menu-open",open);
  $("mobile-chats").setAttribute("aria-expanded",open);
}
$("mobile-chats").onclick = () => setMenu(!$("dashboard").classList.contains("menu-open"));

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
}

function display(chat) {
  active = chat;
  $("title").textContent = chat.title || "New conversation";
  $("owner").textContent = chat.owner ? "Started by " + chat.owner : "";
  $("chat").replaceChildren();
  for (const turn of chat.turns) {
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
  retry = null;
  $("question").value = $("status").textContent = "";
  $("mode").value = "ask";
  display({id:crypto.randomUUID(),revision:0,turns:[]});
  setMenu(false);
}

async function selectChat(id) {
  if (busy) return;
  const ticket = ++view;
  try {
    const chat = await api("read",{id});
    if (ticket !== view || !user) return;
    retry = null;
    $("question").value = $("status").textContent = "";
    $("mode").value = user.role === "lead" && chat.owner !== user.username ? "reply" : "ask";
    display(chat);
    setMenu(false);
  } catch (e) { $("status").textContent = e.message; }
}

async function refresh() {
  const ticket = view, wantedPage = page;
  const data = await api("list",{page});
  if (ticket !== view || wantedPage !== page) return;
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
  if (active?.revision && !busy) {
    const id = active.id, chat = await api("read",{id});
    if (ticket === view && !busy && active?.id === id && chat.revision > active.revision) display(chat);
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

$("question").onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!busy) $("composer").requestSubmit();
  }
};
$("composer").onsubmit = async e => {
  e.preventDefault();
  const text = $("question").value.trim(), mode = $("mode").value;
  if (busy || !text || !active) return;
  if (!retry || retry.text !== text || retry.mode !== mode)
    retry = {id:active.id,revision:active.revision,requestId:crypto.randomUUID(),text,mode};
  busy = $("send").disabled = $("new-chat").disabled = $("question").disabled = $("mode").disabled = true;
  $("status").textContent = mode === "reply" ? "Sending…" : "Bali Agent is replying…";
  try {
    const chat = await api("send",retry);
    display(chat);
    retry = null;
    $("question").value = $("status").textContent = "";
    page = 0;
    await refresh();
  } catch (err) {
    $("status").textContent = err.message;
    if (err.status === 409) {
      retry = null;
      try { display(await api("read",{id:active.id})); }
      catch (readError) { $("status").textContent = readError.message; }
    }
  } finally {
    busy = $("send").disabled = $("new-chat").disabled = $("question").disabled = $("mode").disabled = false;
    $("question").focus();
  }
};
if (!token) enter().catch(e => { if (e.status !== 401) $("login-msg").textContent = e.message; });
