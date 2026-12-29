// Roda dentro do contêiner openwa: node - <parear|chave|estado|plugin|plugin-estado|chave-transcritor|sem-transcritor> < openwa.cjs
// Mensagens e QR Code saem em stderr. stdout traz só o resultado (a chave ou o estado),
// para o mcp-wa.sh gravá-lo sem mostrar na tela.
const fs = require('fs');
const { PNG } = require('/app/node_modules/pngjs');

const SESSAO = 'whatsapp';
const CHAVE = 'conector-claude';
const CHAVE_T = 'transcritor';
const PLUGIN = 'descarta-midia';
const AVISO_T = 'http://transcritor:8081/webhook';
const [acao, opcao] = process.argv.slice(2);
const diz = t => process.stderr.write(t + '\n');
const espera = s => new Promise(r => setTimeout(r, s * 1000));

async function api(metodo, caminho, corpo) {
  const r = await fetch('http://127.0.0.1:2785/api' + caminho, {
    method: metodo,
    headers: { 'X-API-Key': fs.readFileSync('/app/data/.api-key', 'utf8').trim(), 'Content-Type': 'application/json' },
    body: corpo && JSON.stringify(corpo),
  });
  const texto = await r.text();
  if (!r.ok) throw Object.assign(new Error(`${metodo} ${caminho}: ${r.status} ${texto.slice(0, 200)}`), { status: r.status });
  return texto ? JSON.parse(texto) : null;
}
const lista = d => (Array.isArray(d) ? d : d.data);

async function pronto() {
  for (let i = 0; i < 60; i++) {
    try {
      if ((await fetch('http://127.0.0.1:2785/api/health')).ok && fs.existsSync('/app/data/.api-key')) return;
    } catch {}
    await espera(2);
  }
  throw new Error('o OpenWA não respondeu em 2 minutos; veja: docker compose logs openwa');
}

// Desenha o PNG do QR Code com meios blocos: duas linhas de módulos por linha de texto.
function desenha(dataUrl) {
  const { width, height, data } = PNG.sync.read(Buffer.from(dataUrl.split(',')[1], 'base64'));
  const escuro = (x, y) => x < width && y < height && data[(y * width + x) * 4] < 128;
  let m = 0;
  while (m < width && !escuro(m, m)) m++; // margem branca
  let f = m;
  while (escuro(f, m)) f++; // topo do marcador de canto = 7 módulos
  const p = (f - m) / 7;
  if (!(p >= 1)) throw new Error('QR Code em formato inesperado; use o painel (guia: vps/README.md)');
  const n = Math.round((width - 2 * m) / p);
  const mod = (c, l) => c >= 0 && l >= 0 && c < n && l < n && escuro(Math.floor(m + (c + 0.5) * p), Math.floor(m + (l + 0.5) * p));
  const cor = v => (v ? 16 : 231);
  for (let l = -2; l < n + 2; l += 2) {
    let s = '';
    for (let c = -2; c < n + 2; c++) s += `\x1b[38;5;${cor(mod(c, l))};48;5;${cor(mod(c, l + 1))}m▀`;
    diz(s + '\x1b[0m');
  }
}

const busca = async () => lista(await api('GET', '/sessions')).find(x => x.name === SESSAO);
const sessao = async () => (await busca()) || api('POST', '/sessions', { name: SESSAO });

async function parear() {
  const s = await sessao();
  let ultimo = '';
  let inicios = 0;
  const fim = Date.now() + 10 * 60e3;
  while (Date.now() < fim) {
    const { status } = await api('GET', `/sessions/${s.id}`);
    if (status === 'ready') return diz('WhatsApp conectado.'), s.id;
    if (['created', 'disconnected', 'failed'].includes(status)) {
      if (++inicios > 5) throw new Error('a sessão não iniciou; veja: docker compose logs openwa');
      await api('POST', `/sessions/${s.id}/start`).catch(e => { if (![400, 409].includes(e.status)) throw e; });
      await espera(5);
    } else if (status === 'action_required') {
      throw new Error('o WhatsApp pediu uma ação no celular ou no painel (guia: vps/README.md)');
    } else if (status === 'qr_ready') {
      const qr = await api('GET', `/sessions/${s.id}/qr`).catch(() => null);
      const img = qr && Object.values(qr).find(v => typeof v === 'string' && v.startsWith('data:image/png'));
      if (img && img !== ultimo) {
        ultimo = img;
        diz('\nNo celular: WhatsApp > Aparelhos conectados > Conectar um aparelho.');
        diz('Leia o código abaixo. Ele muda a cada poucos segundos: use sempre o último.\n');
        desenha(img);
      }
    }
    await espera(2);
  }
  throw new Error('tempo esgotado; rode "./mcp-wa.sh parear" de novo');
}

// Chave com papel operator (exigido pela busca de mensagens e pela escrita), limitada a esta
// sessão. Quem decide se a escrita existe é PERMITIR_ESCRITA, no .env.
async function semChave(nome) {
  for (const k of lista(await api('GET', '/auth/api-keys'))) if (k.name === nome) await api('DELETE', `/auth/api-keys/${k.id}`);
}
async function novaChave(id, nome = CHAVE) {
  await semChave(nome);
  const { apiKey } = await api('POST', '/auth/api-keys', { name: nome, role: 'operator', allowedSessions: [id] });
  if (!apiKey) throw new Error('o OpenWA não devolveu a chave');
  process.stdout.write(apiKey);
}

// O plugin tira a mídia de toda mensagem antes de ela ser guardada. Carregar não ativa: é preciso
// ativá-lo uma vez, e o estado sobrevive a reinícios.
const plugin = async () => lista(await api('GET', '/plugins')).find(p => p.id === PLUGIN || p.name === PLUGIN);
async function ativaPlugin() {
  for (let i = 0; i < 30; i++) {
    const p = await plugin().catch(() => null);
    if (p && p.status === 'enabled') return;
    if (p) await api('POST', `/plugins/${PLUGIN}/enable`).catch(() => null);
    await espera(2);
  }
  throw new Error(`o plugin ${PLUGIN} não ficou ativo; o download de mídia NÃO foi ligado`);
}

// Tira o que o transcritor deixou no OpenWA: a chave dele e os avisos de chegada.
async function semTranscritor() {
  await semChave(CHAVE_T);
  for (const s of lista(await api('GET', '/sessions'))) {
    for (const w of lista(await api('GET', `/sessions/${s.id}/webhooks`))) {
      if (w.url === AVISO_T) await api('DELETE', `/sessions/${s.id}/webhooks/${w.id}`);
    }
  }
}

(async () => {
  await pronto();
  if (acao === 'estado') process.stdout.write((await busca())?.status ?? 'sem sessão');
  else if (acao === 'parear') {
    const id = await parear();
    if (opcao !== 'manter-chave') await novaChave(id);
  } else if (acao === 'chave') await novaChave((await sessao()).id);
  else if (acao === 'plugin') await ativaPlugin();
  else if (acao === 'plugin-estado') process.stdout.write((await plugin())?.status ?? 'ausente');
  else if (acao === 'chave-transcritor') {
    const s = await busca();
    if (!s) throw new Error('ainda não há sessão; rode antes: ./mcp-wa.sh parear');
    await novaChave(s.id, CHAVE_T);
  } else if (acao === 'sem-transcritor') await semTranscritor();
  else if (acao === 'tem-chave-transcritor') {
    process.stdout.write(lista(await api('GET', '/auth/api-keys')).some(k => k.name === CHAVE_T) ? 'sim' : 'nao');
  }
  else throw new Error('ação desconhecida');
})().catch(e => { diz('ERRO: ' + e.message); process.exit(1); });
