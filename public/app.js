const $ = id => document.getElementById(id);
const ehIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const standalone = window.navigator.standalone || matchMedia("(display-mode: standalone)").matches;
let sub = null;

function b64ToUint8(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

function ui(ativo) {
  $("status").textContent = ativo ? "Ativo ✅" : "Desativado";
  $("btnToggle").textContent = ativo ? "Desativar" : "Ativar notificações";
  $("btnTeste").disabled = !ativo;
}

function salvarLocal() {
  try { localStorage.setItem("lembretes", JSON.stringify({ i: $("intervalo").value, t: $("texto").value })); } catch (e) {}
}
function carregarLocal() {
  try {
    const c = JSON.parse(localStorage.getItem("lembretes") || "null");
    if (c) { $("intervalo").value = c.i; $("texto").value = c.t || ""; }
  } catch (e) {}
}

async function api(path, body) {
  const r = await fetch("/api/" + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).erro || "erro " + r.status);
  return r.json();
}

function enviarConfig() {
  salvarLocal();
  return api("subscribe", {
    subscription: sub.toJSON(), interval: Number($("intervalo").value), texto: $("texto").value
  });
}

async function ativar() {
  $("aviso").textContent = "";
  if (await Notification.requestPermission() !== "granted") {
    $("aviso").textContent = "Permissão negada. Libere em Ajustes > Notificações > Lembretes.";
    return;
  }
  const reg = await navigator.serviceWorker.ready;
  const { publicKey } = await (await fetch("/api/vapid")).json();
  sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToUint8(publicKey) });
  await enviarConfig();
  ui(true);
  $("aviso").textContent = "Pronto! Pode fechar o app, os avisos continuam chegando.";
}

async function desativar() {
  await api("unsubscribe", { endpoint: sub.endpoint });
  await sub.unsubscribe();
  sub = null; ui(false); $("aviso").textContent = "";
}

$("btnToggle").onclick = async () => {
  $("btnToggle").disabled = true;
  try { sub ? await desativar() : await ativar(); }
  catch (e) { $("aviso").textContent = "Erro: " + e.message; }
  $("btnToggle").disabled = false;
};
$("btnTeste").onclick = () => api("test", { endpoint: sub.endpoint }).catch(e => $("aviso").textContent = e.message);
$("intervalo").onchange = $("texto").onchange = () => { salvarLocal(); if (sub) enviarConfig().catch(() => {}); };

(async function init() {
  carregarLocal();
  if (ehIOS && !standalone) { $("ios").hidden = false; $("btnToggle").disabled = true; return; }
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    $("aviso").textContent = "Este navegador não suporta notificações push (iOS 16.4+ necessário).";
    $("btnToggle").disabled = true; return;
  }
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  sub = await reg.pushManager.getSubscription();
  ui(!!sub);
})();
