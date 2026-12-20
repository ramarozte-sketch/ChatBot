"""Cria uma chave API (sk-...) para a conta de administrador diretamente na base de dados do Open WebUI.
Usado pelo instalador quando a verificacao em dois passos impede entrar so com a palavra-passe.
Nao apaga as chaves existentes (a da app do telemovel continua a funcionar). Escreve a chave nova no stdout."""
import hashlib, json, os, sqlite3, sys, time, uuid

db = sys.argv[1]
email = (sys.argv[2] if len(sys.argv) > 2 else '').strip().lower()
con = sqlite3.connect(db, timeout=30)
cur = con.cursor()
row = None
if email:
    row = cur.execute("SELECT id FROM user WHERE lower(email)=? AND role='admin'", (email,)).fetchone()
if not row:
    row = cur.execute("SELECT id FROM user WHERE role='admin' ORDER BY created_at LIMIT 1").fetchone()
if not row:
    sys.exit(2)
uid = row[0]
chave = 'sk-' + uuid.uuid4().hex
agora = int(time.time())
cur.execute("DELETE FROM api_key WHERE id=?", (f'key_{uid}_instalador',))
cur.execute(
    "INSERT INTO api_key (id, user_id, key, data, expires_at, last_used_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
    (f'key_{uid}_instalador', uid, hashlib.sha256(chave.encode()).hexdigest(),
     json.dumps({'hint': f'{chave[:3]}\u2026{chave[-4:]}'}), None, None, agora, agora))
con.commit()
print(chave)
