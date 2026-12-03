const form = document.querySelector("form");
const conversation = document.querySelector("#chat");
const input = document.querySelector("#question");
const statusLine = document.querySelector("#status");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
let history = [];
const formats = document.querySelector("#formats");

function inlineText(parent, text) {
  text.split(/\*\*([^*\n]+)\*\*/).forEach((part, i) => {
    if (i % 2 === 0) parent.append(document.createTextNode(part));
    else {
      const bold = document.createElement("b");
      bold.textContent = part;
      parent.append(bold);
    }
  });
}

function renderAnswer(box, content) {
  const lines = content.split(/\r?\n/);
  const cells = line => line.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
  for (let i = 0; i < lines.length; i++) {
    const headers = cells(lines[i]);
    const dividers = cells(lines[i + 1] || "");
    if (lines[i].includes("|") && headers.length === dividers.length &&
        dividers.every(cell => /^:?-{3,}:?$/.test(cell))) {
      const scroll = document.createElement("div");
      scroll.className = "table-scroll";
      const table = document.createElement("table");
      const head = table.createTHead().insertRow();
      for (const title of headers) {
        const th = document.createElement("th");
        th.scope = "col";
        inlineText(th, title);
        head.append(th);
      }
      const body = table.createTBody();
      i++;
      while (i + 1 < lines.length && lines[i + 1].includes("|") && cells(lines[i + 1]).length === headers.length) {
        const row = body.insertRow();
        for (const value of cells(lines[++i])) inlineText(row.insertCell(), value);
      }
      scroll.append(table);
      box.append(scroll);
    } else {
      inlineText(box, lines[i].replace(/^\s*[-*] /, "• "));
      if (i + 1 < lines.length) box.append(document.createTextNode("\n"));
    }
  }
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
  formats.hidden = true;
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
  await sendQuestion(input.value.trim(), true);
};
formats.onclick = event => {
  if (event.target.tagName === "BUTTON") sendQuestion(event.target.textContent, false);
};
async function sendQuestion(question, clearDraft) {
  if (!question || send.disabled) return;
  document.querySelector("#empty").hidden = true;
  const box = append("user", question);
  const messages = [...history.slice(-14), {role:"user", content:question}];
  send.disabled = reset.disabled = input.disabled = true;
  formats.hidden = true;
  statusLine.textContent = "Replying…";
  try {
    const res = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({messages})});
    const result = await res.json();
    if (!res.ok || !result.answer) throw new Error(result.error || "Please try again.");
    append("assistant", result.answer);
    history = [...messages, {role:"assistant", content:result.answer}];
    if (clearDraft) input.value = "";
    statusLine.textContent = "";
  } catch (err) {
    box.remove();
    statusLine.textContent = err.message || "Connection failed. Please try again.";
  } finally {
    input.disabled = reset.disabled = send.disabled = false;
    formats.hidden = history.length === 0;
    input.focus();
  }
}
