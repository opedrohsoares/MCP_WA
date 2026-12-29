# Segurança

## Como relatar uma falha

Use **[Security → Report a vulnerability](https://github.com/opedrohsoares/MCP_WA/security/advisories/new)** no GitHub. Se essa opção não aparecer, abra uma issue pedindo um contato privado, **sem descrever a falha**. Nunca inclua senhas, tokens, endereços ou mensagens reais.

Falhas no OpenWA, no mcp-auth-proxy ou no Caddy devem ser relatadas aos respectivos projetos.

## O que se protege

1. **As mensagens**, inclusive as de outras pessoas.
2. **A sessão do WhatsApp.** Quem copia o volume `openwa-data` consegue agir como você no WhatsApp, inclusive enviar mensagens.

## Camadas

| Camada | Regra | Arquivo |
|--------|-------|---------|
| Filtro | Caminho fora da forma canônica (`%`, `//`, `/./`, `/../`) responde `404` | `deploy/caddy/regras.caddy` |
| Filtro | IPs da Anthropic em `/mcp`, `/.idp/token`, `/.idp/register` (este, só com a página aberta) e metadados | `deploy/caddy/regras.caddy` |
| Filtro | Telas de login só com o sinal `/config/login-aberto`, que vive em memória | `deploy/caddy/regras.caddy` |
| Filtro | Início do login só com retorno para o Claude | `deploy/caddy/regras.caddy` |
| Filtro | Senha e confirmação só quando enviadas pelas próprias telas (cabeçalho `Origin`) | `deploy/caddy/regras.caddy` |
| Filtro | Cabeçalhos de segurança em toda resposta, nas duas modalidades: HSTS, CSP restrita, `nosniff`, `no-store`, `X-Frame-Options` | `deploy/caddy/regras.caddy` |
| Auth | OAuth 2.1 com PKCE. Token de acesso de 24 horas e renovação de 30 dias, com rotação | `deploy/docker-compose.yml` |
| OpenWA | MCP somente leitura, salvo com `PERMITIR_ESCRITA=true` | `deploy/docker-compose.yml` |
| OpenWA | Chave limitada a uma sessão, sem acesso administrativo | `deploy/lib/openwa.cjs` |
| Transcrição (opcional) | Desligada por padrão. O plugin `descarta-midia` é ativado antes de o download de mídia ser ligado, e o `verificar` falha sem ele. Chave própria, limitada à sessão. `ffmpeg` só abre arquivo local e contêineres de mídia, sem as chaves no ambiente. Os achados da busca nas transcrições só saem para conversas que a chave de quem pede pode ler | `deploy/transcricao.yml`, `deploy/mcp-wa.sh`, `transcritor/` |
| Rede | `interna` e `borda` sem saída para a internet; no modo túnel, o `tunel` só alcança o `filtro` (rede `entrada`); painel não publicado, salvo com `painel.yml`, e então só em `127.0.0.1` | `deploy/docker-compose.yml`, `deploy/tunel.yml` |
| Contêineres | Capacidades do Linux retiradas (o `openwa` mantém as que o início dele exige; o `filtro` só recebe `NET_BIND_SERVICE` na VPS), raiz somente leitura, pastas temporárias sem execução e teto de memória e de processos | `deploy/docker-compose.yml`, `deploy/vps.yml`, `deploy/tunel.yml` |

## Limites conhecidos

- **Instruções escondidas em mensagens.** Qualquer pessoa pode lhe mandar um texto feito para enganar o modelo. Por padrão, este servidor não tem ferramentas de escrita, mas o Claude pode ter **outros** conectores com esse poder. Com `PERMITIR_ESCRITA=true`, o risco passa a existir aqui também: uma mensagem recebida pode tentar fazer o Claude escrever a outra pessoa em seu nome. Desconfie se ele propuser uma ação que você não pediu e mantenha a confirmação manual das ferramentas que escrevem.
- **Com a escrita ligada, um acesso indevido também envia mensagens.** Quem obtiver um token do conector poderá escrever como você, e não só ler. Desligue a escrita quando não a estiver usando.
- **O "somente leitura" vale para o MCP, não para a chave.** `PERMITIR_ESCRITA=false` retira as ferramentas de escrita do MCP, que é o único caminho aberto ao Claude. A chave que o `auth` guarda tem o papel `operator`, exigido pela busca de mensagens, e esse papel também escreve pela API REST do OpenWA: envia mensagens, cria webhooks e apaga a sessão. Quem invadir o contêiner `auth` ou ler o `auth.env` no servidor tem esse poder, mesmo com a escrita desligada. O filtro só encaminha `/mcp`, e a API REST não tem porta publicada.
- **Com a transcrição ligada, o áudio sai do servidor.** Ele vai para a OpenRouter e para o provedor do modelo. O pedido exige provedores sem retenção de dados, mas quem cumpre isso são eles. O `transcritor` fica no caminho de todas as chamadas do MCP, tem saída para a internet, guarda a chave da OpenRouter e uma chave `operator` do OpenWA, e processa com `ffmpeg` arquivos enviados por qualquer pessoa: uma falha nele expõe as mensagens. O texto das transcrições fica sem criptografia no volume `transcritor-data`, e os áudios e vídeos transcritos ficam no banco do OpenWA. No modo `chegada`, o aviso de mensagem nova não tem assinatura conferida: só a rede interna o alcança.
- **Os IPs da Anthropic são compartilhados** por todos os clientes dela. O filtro reduz a exposição, mas quem autentica é o token.
- **O endereço não é segredo.** Na VPS, o certificado HTTPS registra o nome em listas públicas (Certificate Transparency). Evite nomes que entreguem o conteúdo, como `whatsapp.seudominio.com.br`. A proteção não depende disso.
- **No modo túnel, a Cloudflare vê o conteúdo.** O HTTPS termina nos servidores dela, e as mensagens lidas pelo Claude passam por lá em texto claro. A conta da Cloudflare também controla a rota do túnel: proteja-a com verificação em duas etapas.
- **Um endereço `sslip.io` depende de terceiros.** Quem controla esse serviço pode desviar o nome para outro servidor e receber os tokens do conector. Serve para testar, não para uso permanente.
- **Os dados não são criptografados pelo projeto.** O administrador do servidor e o provedor têm acesso técnico ao disco. Trate backups como dado sensível.
- **A chave administrativa do OpenWA** fica no volume `openwa-data` e no `.env` (`API_MASTER_KEY`). O filtro impede o uso dela pela internet, mas quem tem acesso ao servidor pode usá-la. Em instalações feitas antes de existir `API_MASTER_KEY`, o OpenWA gerou a chave sozinho e a escreveu inteira no log do primeiro início: não compartilhe esse log e descarte-o com `docker compose up -d --force-recreate openwa`.
- **Fechar a página de senha não derruba quem já está conectado.** Para isso, use `revogar`.

## Suspeita de acesso indevido

1. **Derrube os acessos ao conector:** `./mcp-wa.sh revogar`. Os tokens emitidos deixam de valer, e a senha e a chave são trocadas.
2. **Se o servidor pode ter sido invadido,** desligue também a sessão: no celular, **Aparelhos conectados** → remova o aparelho. Só trocar a senha não basta, porque a sessão pode ter sido copiada.
3. Consulte os acessos: `docker compose logs filtro`.
4. Reinstale num servidor limpo antes de parear de novo.
