# Fixtures do transcritor

Os arquivos desta pasta são **sintéticos**: reproduzem o formato das respostas do OpenWA 0.42.1,
com identificadores, números e textos inventados. Nenhum dado de conversa real entra aqui.

Fatos observados na pilha de teste em 2026-12-29 (OpenWA 0.42.1, `MEDIA_DOWNLOAD_ENABLED=true`,
plugin `descarta-midia` ativo):

## Respostas do `/mcp`

- `POST /mcp` responde `200` com `content-type: text/event-stream`: uma linha `event: message` e uma
  linha `data: {json}` com o JSON-RPC inteiro.
- O resultado de uma ferramenta é um único bloco `text`: prefixo fixo, `<untrusted_whatsapp_data nonce="…">`,
  o JSON compacto em uma linha, e a tag de fechamento com o mesmo nonce.
- Resposta cortada: o JSON é interrompido no meio, a tag de fechamento continua inteira e depois dela vem
  `\n…[truncated: <n> bytes in all…]`.
- `MessageList` (args `sessionId`, `chatId`, …): `{"messages":[…],"total":n}`. Cada mensagem traz `id` (UUID
  interno), `waMessageId`, `sessionId`, `chatId`, `type`, `direction`. `metadata` é `null` enquanto a mídia
  não foi buscada; depois de buscada vira `{"media":{"mimetype","omitted":true,"sizeBytes"}}`.
- `MessageHistory` (args `sessionId`, `chatId`, …): lista direta de mensagens; aqui `id` **é** o id do WhatsApp
  (o mesmo valor de `waMessageId` na lista) e não há `sessionId` em cada item.
- `MessageSearch` (args `q`, `chatId`, …; **sem** `sessionId`): `{"hits":[…],"total","tookMs","provider"}`.
  Cada hit traz `messageId` (UUID), `waMessageId`, `sessionId`, `chatId`, `type`.
- Tipos: nota de voz e áudio chegam como `type: "audio"`; vídeo como `"video"`; mensagem apagada como
  `"revoked"`. Não existe campo separado de "apagada".
- Só o `type` indica mídia: não dá para depender de `metadata`.

## Rotas de mídia

- O id aceito em `/api/sessions/{s}/messages/{chatId}/{id}/media` é o **`waMessageId`** (com URL-encode).
  O UUID interno devolve 404.
- Na chegada, com o plugin ativo: `GET …/media` → 404 para foto, áudio e vídeo; `mediaPath` nulo e nenhum
  arquivo em `/app/data/media`.
- `POST …/media` → 200 `{"mimetype","sizeBytes","fetched":true}`; em seguida `GET …/media` → 200 com os bytes
  (áudio `audio/ogg`, vídeo `video/mp4`). A busca sob demanda **não** é descartada pelo plugin.
- A mídia buscada fica guardada dentro do banco (`openwa.sqlite`), não em arquivo.
- Limite de requisições da API: 10 por segundo, 100 por minuto, 1000 por hora, por chave. Acima disso vem
  `429` com cabeçalhos `Retry-After`. O transcritor precisa tratar `429` como falha temporária.

## Plugin

- O manifesto tem de se chamar `manifest.json` (a 0.42.1 ignora `plugin.json`).
- Instalação: pasta montada somente leitura em `/plugins` e `PLUGINS_DIR=/plugins` (montar dentro de
  `/app/data` quebra o `chown` da inicialização).
- Carregar não ativa: `POST /api/plugins/descarta-midia/enable` uma vez, com chave de administrador. O estado
  sobrevive a reinícios.

## Memória

- Contêiner do OpenWA com uma sessão pareada e download ligado: cerca de 950 MiB de 3 GiB.

## Ainda não verificado nesta etapa

- Papel mínimo da chave para o `POST …/media` (a documentação diz OPERATOR; a prova usou a chave de
  administrador). Fica para a etapa de implantação.

## Aviso (webhook) real, conferido na pilha de teste em 2026-12-29

Envelope: `{event, timestamp, sessionId, idempotencyKey, deliveryId, data}`; cabeçalhos
`X-OpenWA-Event`, `X-OpenWA-Delivery-Id`, `X-OpenWA-Idempotency-Key`, `X-OpenWA-Retry-Count`.

- `message.received`: `data` tem `id` (o id do WhatsApp, o mesmo das rotas de mídia), `chatId`,
  `type` (`audio`, `image`...), `kind`, `from`, `to`, `fromMe`, `body`, `timestamp`, `contact`,
  `isGroup`, `isStatusBroadcast`, `isForwarded`, `forwardingScore`, `isLidSender`. Não há `waMessageId`.
- `message.revoked`: `data` tem `id` (o id do aviso de exclusão), **`revokedId`** (o id da mensagem
  apagada), `chatId`, `type: "revoked"`, `from`, `to`, `body`, `timestamp`.
