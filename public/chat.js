const form = document.querySelector("form");
const conversation = document.querySelector("#chat");
const input = document.querySelector("#question");
const statusLine = document.querySelector("#status");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
let history = [];
// Render assistant Markdown locally. User messages are always inserted as text.
const markdown = window.markdownit({ html: false, breaks: true, linkify: true }).disable("image");
markdown.renderer.rules.table_open = () => '<div class="table-scroll"><table>';
markdown.renderer.rules.table_close = () => '</table></div>';

function renderAnswer(box, content) {
  const body = document.createElement("div");
  body.className = "answer";
  body.innerHTML = markdown.render(content);
  box.append(body);
}

function append(role, content) {
  const box = document.createElement("article");
  box.className = "turn " + role;
  const name = document.createElement("strong");
  name.textContent = role === "user" ? "You" : "Bali Agent";
  box.append(name);
  if (role === "assistant") {
    renderAnswer(box, content);
  } else {
    box.append(document.createTextNode(content));
  }
  conversation.append(box);
  conversation.scrollTop = conversation.scrollHeight;
  return box;
}
reset.onclick = () => {
  history = [];
  conversation.querySelectorAll("article").forEach(box => box.remove());
  document.querySelector("#empty").hidden = false;
  statusLine.textContent = "";
  input.value = "";
  input.focus();
};
input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) form.requestSubmit();
  }
};
form.onsubmit = async event => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || send.disabled) return;
  document.querySelector("#empty").hidden = true;
  const box = append("user", question);
  const messages = [...history.slice(-14), {role:"user", content:question}];
  send.disabled = reset.disabled = input.disabled = true;
  statusLine.textContent = "Replying…";
  try {
    const res = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({messages})});
    const result = await res.json();
    if (!res.ok || !result.answer) throw new Error(result.error || "Please try again.");
    append("assistant", result.answer);
    history = [...messages, {role:"assistant", content:result.answer}];
    input.value = "";
    statusLine.textContent = "";
  } catch (err) {
    box.remove();
    statusLine.textContent = err.message || "Connection failed. Please try again.";
  } finally {
    input.disabled = reset.disabled = send.disabled = false;
    input.focus();
  }
};
