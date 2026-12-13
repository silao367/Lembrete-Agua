import os, json, time, random, hashlib, urllib.request
from flask import Flask, jsonify, request
from pywebpush import webpush, WebPushException

app = Flask(__name__)

VAPID_PUBLIC = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:exemplo@exemplo.com")
CRON_SECRET = os.environ.get("CRON_SECRET", "")
REDIS_URL = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL")
REDIS_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN")

INTERVALOS = {5, 10, 15, 20, 30, 45, 60, 90, 120, 150, 180}  # minutos (múltiplos de 5; o cron roda a cada 5 min)
TOLERANCIA = 90                   # segundos de folga para atrasos do cron

MENSAGENS = [
    "💧 Hora de beber água!",
    "🧍 Levante e alongue o corpo um pouco.",
    "👀 Descanse a vista: olhe para longe por 20 segundos.",
    "🧘 Respire fundo 5 vezes.",
    "📝 Revise suas tarefas do dia.",
    "🚶 Que tal uma caminhada rápida?",
]


def redis(*cmd):
    req = urllib.request.Request(
        REDIS_URL,
        data=json.dumps(list(cmd)).encode(),
        headers={"Authorization": f"Bearer {REDIS_TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())["result"]


def sub_id(endpoint):
    return hashlib.sha256(endpoint.encode()).hexdigest()


def enviar(sub, titulo, corpo):
    """Envia um push. Retorna (ok, expirou)."""
    try:
        webpush(
            subscription_info=sub,
            data=json.dumps({"title": titulo, "body": corpo}),
            vapid_private_key=VAPID_PRIVATE,
            vapid_claims={"sub": VAPID_SUBJECT},
            ttl=3600,
        )
        return True, False
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        return False, status in (404, 410)
    except Exception:
        return False, False


def vapid():
    return jsonify(publicKey=VAPID_PUBLIC)


def subscribe():
    d = request.get_json(silent=True) or {}
    sub = d.get("subscription") or {}
    endpoint = sub.get("endpoint")
    intervalo = int(d.get("interval", 30))
    if not endpoint or intervalo not in INTERVALOS:
        return jsonify(erro="dados inválidos"), 400

    texto = (d.get("texto") or "").strip()[:100]
    primeira = not redis("HEXISTS", "subs", sub_id(endpoint))
    registro = {"sub": sub, "interval": intervalo, "texto": texto, "last_sent": int(time.time())}
    redis("HSET", "subs", sub_id(endpoint), json.dumps(registro))

    if primeira:  # notificação de confirmação
        ok, expirou = enviar(sub, "Lembretes ativados ✅", f"Você será avisado a cada {intervalo} min.")
        if not ok:
            redis("HDEL", "subs", sub_id(endpoint))
            return jsonify(erro="falha ao enviar push de teste"), 400
    return jsonify(ok=True)


def unsubscribe():
    endpoint = (request.get_json(silent=True) or {}).get("endpoint")
    if endpoint:
        redis("HDEL", "subs", sub_id(endpoint))
    return jsonify(ok=True)


def teste():
    endpoint = (request.get_json(silent=True) or {}).get("endpoint")
    raw = redis("HGET", "subs", sub_id(endpoint)) if endpoint else None
    if not raw:
        return jsonify(erro="não inscrito"), 404
    reg = json.loads(raw)
    ok, _ = enviar(reg["sub"], "Lembrete", reg["texto"] or random.choice(MENSAGENS))
    return jsonify(ok=ok)


def cron():
    auth = request.headers.get("Authorization", "")
    chave = request.args.get("secret", "")
    if not CRON_SECRET or (auth != f"Bearer {CRON_SECRET}" and chave != CRON_SECRET):
        return jsonify(erro="não autorizado"), 401

    agora = int(time.time())
    flat = redis("HGETALL", "subs") or []
    enviados = removidos = 0
    for i in range(0, len(flat), 2):
        sid, raw = flat[i], flat[i + 1]
        reg = json.loads(raw)
        if agora - reg["last_sent"] < reg["interval"] * 60 - TOLERANCIA:
            continue
        ok, expirou = enviar(reg["sub"], "Lembrete", reg["texto"] or random.choice(MENSAGENS))
        if ok:
            reg["last_sent"] = agora
            redis("HSET", "subs", sid, json.dumps(reg))
            enviados += 1
        elif expirou:
            redis("HDEL", "subs", sid)
            removidos += 1
    return jsonify(enviados=enviados, removidos=removidos, total=len(flat) // 2)


HANDLERS = {
    "vapid": vapid,
    "subscribe": subscribe,
    "unsubscribe": unsubscribe,
    "test": teste,
    "cron": cron,
}


@app.route("/", defaults={"path": ""}, methods=["GET", "POST"])
@app.route("/<path:path>", methods=["GET", "POST"])
def roteador(path):
    # a Vercel manda a ação em ?a=... (via rewrite); se não vier, usa o fim do caminho
    acao = request.args.get("a") or path.rstrip("/").split("/")[-1]
    fn = HANDLERS.get(acao)
    if not fn:
        return jsonify(erro="rota não encontrada", caminho=request.path, acao=acao), 404
    return fn()
