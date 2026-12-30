# MCP_WA

Seu WhatsApp como conector MCP do Claude, hospedado por você e **somente leitura por padrão**.

O Claude passa a consultar suas conversas, contatos e grupos para dar contexto às respostas. Na configuração de fábrica, ele **não envia nem altera nada**: as ferramentas de escrita nem são publicadas. Se você quiser que o Claude também envie mensagens, há uma variável para isso, [`PERMITIR_ESCRITA`](#ligar-a-escrita), que vem como `false`.

O projeto junta peças prontas e acrescenta a camada de segurança que falta para publicá-las na internet:

| Peça | Papel |
|------|-------|
| [OpenWA](https://github.com/rmyndharis/OpenWA) | Mantém a sessão do WhatsApp e oferece as ferramentas MCP |
| [mcp-auth-proxy](https://github.com/sigbit/mcp-auth-proxy) | Login OAuth 2.1 com senha, exigido pelos conectores do Claude |
| [Caddy](https://caddyserver.com) | HTTPS e filtro: só passa o que o Claude precisa |
| `mcp-wa.sh` | Instala, conecta, verifica e revoga acessos com um comando para cada coisa |
| `transcritor` (opcional) | Transcreve áudios e vídeos das conversas lidas, pela OpenRouter. Vem desligado |

> **Leia antes de instalar**
>
> - O OpenWA **não é oficial**: ele usa o WhatsApp Web de forma automatizada, o que pode contrariar os termos do WhatsApp e levar ao bloqueio do número. O modo somente leitura reduz a exposição, mas não elimina o risco.
> - O servidor guarda uma cópia das suas mensagens de texto, e o que o Claude consultar é enviado à Anthropic. Isso inclui mensagens de **outras pessoas**. Veja [Privacidade](#privacidade).

## Sumário

- [Como funciona](#como-funciona)
- [Instalação](#instalação)
- [Conectar no Claude](#conectar-no-claude)
- [Exemplos de uso](#exemplos-de-uso)
- [Ferramentas disponíveis](#ferramentas-disponíveis)
- [Ligar a escrita](#ligar-a-escrita)
- [Transcrição de áudio e vídeo](#transcrição-de-áudio-e-vídeo)
- [Comandos do mcp-wa.sh](#comandos-do-mcp-wash)
- [Configuração](#configuração)
- [Segurança](#segurança)
- [Privacidade](#privacidade)
- [Testes](#testes)
- [Para agentes de IA](#para-agentes-de-ia)

## Como funciona

```
 Claude                          Seu servidor (Docker)
┌──────────┐ HTTPS ┌──────────────────────────────────────────┐      ┌──────────┐
│ conector │ ────> │ filtro ──────> auth ────────> openwa     │ ───> │ WhatsApp │
└──────────┘       │ (Caddy)   (OAuth + senha)      (MCP)     │      └──────────┘
                   └──────────────────────────────────────────┘
```

1. O **filtro** recebe a chamada. No uso normal, só aceita os IPs de saída da Anthropic e só os caminhos do MCP. O resto responde `404`.
2. O **auth** confere o token que o Claude recebeu no login e o troca pela chave interna do OpenWA. Essa chave nunca sai do servidor.
3. O **openwa** executa a consulta e devolve o resultado.

A página de senha fica **fechada** e só abre por alguns minutos, quando você manda, para conectar o Claude.

## Instalação

Escolha onde hospedar. As duas opções usam os mesmos arquivos e o mesmo script.

| | VPS | Cloudflare Tunnel |
|---|-----|-------------------|
| **Indicado para** | A maioria dos casos | Quem já tem um computador ligado 24 horas |
| **Precisa de** | Uma VPS com IP público | Docker e um domínio na Cloudflare |
| **Portas abertas** | 80 e 443 | Nenhuma |
| **HTTPS** | Caddy, automático | Cloudflare |
| **Guia** | 📘 **[Instalar numa VPS da Hostinger](deploy/vps/README.md)** | 📘 **[Instalar com Cloudflare Tunnel](deploy/tunel/README.md)** |

Para a VPS, sugerimos a **[Hostinger](https://www.hostinger.com/br?REFERRALCODE=KTDFALECOTW5)** (link de indicação). O guia explica cada comando, resolve problemas comuns e traz um **[prompt pronto para a sua IA conduzir a instalação](deploy/vps/README.md#instalar-com-a-ajuda-de-uma-ia)**. Ele serve para qualquer servidor Linux com Docker e as portas 80 e 443 livres.

Resumo, para quem já tem familiaridade:

1. Aponte um registro DNS `A` (ex.: `mcp.seudominio.com.br`) para o IP da VPS.
2. Na VPS, como root:

   ```bash
   git clone https://github.com/opedrohsoares/MCP_WA.git /opt/mcp-wa
   cd /opt/mcp-wa/deploy
   ./mcp-wa.sh configurar vps mcp.seudominio.com.br
   ./mcp-wa.sh parear        # leia o QR Code com o celular
   ./mcp-wa.sh verificar
   ```

3. Conecte no Claude, como explicado a seguir.

### Requisitos

- Docker com Compose v2, `openssl`, `curl` e `bash`
- Processador x86-64 ou ARM64
- 4 GB de RAM. Com uma conta em uso, o conjunto fica perto de 1,2 GB
- Cerca de 10 GB livres em disco (as imagens ocupam perto de 3 GB)

## Conectar no Claude

1. No servidor, abra a página de senha. Ela fecha sozinha em 10 minutos:

   ```bash
   ./mcp-wa.sh login abrir
   ```

2. Em [claude.ai](https://claude.ai) → **Configurações** → **Conectores** → **Adicionar conector personalizado**, informe `https://mcp.seudominio.com.br/mcp`.
3. Clique em **Conectar** e digite a senha do conector, que está em `deploy/senha-do-conector.txt`.
4. Assim que o conector aparecer conectado, feche a página: `./mcp-wa.sh login fechar`.
5. Guarde a senha num gerenciador de senhas e apague o arquivo.

O conector vale para toda a sua conta: web, computador e celular. O acesso se renova sozinho com a página fechada. Depois de cerca de 30 dias sem uso, é preciso conectar de novo.

> **Só o Claude conecta, e pela conta.** O filtro aceita apenas o endereço de retorno e os IPs do Claude. Outros clientes MCP, e o `claude mcp add` do Claude Code, que se conecta a partir do seu computador, são recusados de propósito. No Claude Code, use o conector já adicionado à sua conta.

## Exemplos de uso

- *"O que ficou combinado com a Ana sobre a reunião de quinta?"*
- *"Procure no WhatsApp a mensagem com o endereço do evento"*
- *"Resuma o que foi discutido hoje no grupo do projeto"*
- *"Quais conversas estão sem resposta minha desde ontem?"*
- *"Quem participa do grupo Condomínio?"*

O histórico completo não vem de imediato. O servidor guarda as mensagens que chegam a partir da conexão, e a ferramenta `MessageHistory` busca as anteriores conversa por conversa, até onde o WhatsApp Web alcança.

## Ferramentas disponíveis

As 27 abaixo são de leitura e estão sempre ativas. Outras 31, de escrita, só aparecem se você [ligar a escrita](#ligar-a-escrita).

### Sessão e conversas (5)

| Ferramenta | Descrição |
|------------|-----------|
| `SessionFindAll` | Lista as sessões e a situação de cada uma |
| `SessionFindOne` | Detalha uma sessão |
| `SessionGetChats` | Lista as conversas, da mais recente para a mais antiga |
| `SessionGetStats` | Conta as sessões por situação |
| `SessionGetPresence` | Última presença informada de um contato |

### Mensagens (4)

| Ferramenta | Descrição |
|------------|-----------|
| `MessageSearch` | Busca por texto nas mensagens guardadas, em todas as conversas |
| `MessageList` | Lista mensagens guardadas, com filtros de conversa, remetente, tipo e data |
| `MessageHistory` | Busca no WhatsApp o histórico de uma conversa |
| `MessageGetReactions` | Reações a uma mensagem |

### Contatos (5)

| Ferramenta | Descrição |
|------------|-----------|
| `ContactFindAll` | Lista os contatos |
| `ContactFindOne` | Detalha um contato |
| `ContactCheckNumber` | Confere se um número tem WhatsApp |
| `ContactResolvePhone` | Descobre o telefone por trás de um identificador interno |
| `ContactGetProfilePicture` | Endereço da foto de perfil |

### Grupos (2)

| Ferramenta | Descrição |
|------------|-----------|
| `GroupFindAll` | Lista os grupos |
| `GroupFindOne` | Detalha um grupo, com os participantes |

### Etiquetas, só no WhatsApp Business (4)

| Ferramenta | Descrição |
|------------|-----------|
| `LabelFindAll` | Lista as etiquetas |
| `LabelFindOne` | Detalha uma etiqueta |
| `LabelListChats` | Conversas com uma etiqueta |
| `LabelListForChat` | Etiquetas de uma conversa |

### Recursos do próprio OpenWA (7)

Ficam vazios se você não configurar nada no painel.

| Ferramenta | Descrição |
|------------|-----------|
| `WebhooksList`, `WebhookFindBySession`, `WebhookFindOne` | Webhooks cadastrados |
| `AutomationRuleFindAll`, `AutomationRuleFindOne` | Regras de resposta automática |
| `TemplateFindAll`, `TemplateFindOne` | Modelos de mensagem |

## Ligar a escrita

A variável `PERMITIR_ESCRITA`, no arquivo `deploy/.env`, vale para o servidor inteiro. Ela vem como `false`.

> **Pense antes de ligar.** Com a escrita ativa, o Claude pode enviar mensagens **em seu nome**. Qualquer pessoa pode lhe mandar um texto feito para induzi-lo a isso, e o envio automatizado aumenta o risco de bloqueio do número. No Claude, mantenha as ferramentas de escrita com **aprovação a cada uso** e leia o destinatário e o texto antes de aprovar.

1. Em `deploy/.env`, troque para `PERMITIR_ESCRITA=true`. Se a linha não existir, acrescente-a.
2. Aplique e confira:

   ```bash
   docker compose up -d
   ./mcp-wa.sh verificar     # avisa que a escrita está ligada
   ```

   O OpenWA reinicia, e o WhatsApp reconecta sozinho em cerca de um minuto. Não é preciso novo QR Code nem novo login.
3. Se as ferramentas novas não aparecerem no Claude, abra outra conversa ou desconecte e conecte o conector (para isso, use `./mcp-wa.sh login abrir`).

Para desligar, volte para `false` e rode `docker compose up -d`. Só o valor exato `true` liga: vazio, `True`, `1` ou um erro de digitação mantêm a leitura.

| Grupo | Ferramentas de escrita |
|-------|------------------------|
| Mensagens (13) | `MessageSendText`, `MessageSendImage`, `MessageSendAlbum`, `MessageSendVideo`, `MessageSendAudio`, `MessageSendDocument`, `MessageSendLocation`, `MessageSendContact`, `MessageSendSticker`, `MessageSendTemplate`, `MessageReply`, `MessageForward`, `MessageReact` |
| Conversas (4) | `SessionMarkChatRead`, `SessionMarkChatUnread`, `SessionSendChatState`, `SessionSubscribePresence` |
| Grupos (5) | `GroupCreate`, `GroupAddParticipants`, `GroupSetSubject`, `GroupSetDescription`, `GroupGetInviteCode` |
| Contatos (2) | `ContactBlock`, `ContactUnblock` |
| Etiquetas (4) | `LabelAddToChat`, `LabelRemoveFromChat`, `LabelUpsert`, `LabelDelete`. As duas últimas não funcionam com o motor usado aqui (whatsapp-web.js) |
| Modelos (3) | `TemplateCreate`, `TemplateUpdate`, `TemplateDelete` |

**O que continua fora, mesmo com a escrita ligada:** apagar ou editar mensagens, apagar conversas, envio em massa, sair de grupos, remover ou promover participantes, alterar o seu perfil e administrar a sessão. O OpenWA não oferece essas ações por MCP.

**Arquivos:** o filtro aceita chamadas de até 1 MB. Para enviar algo maior, passe ao Claude um endereço público do arquivo, em vez do conteúdo.

## Transcrição de áudio e vídeo

Opcional e **desligada por padrão**. Ligada, o Claude passa a receber também o que foi falado: quando ele lê mensagens (`MessageList`, `MessageHistory`, `MessageSearch`), a resposta ganha um segundo bloco com o texto de cada áudio e de cada vídeo. A resposta original do OpenWA não é alterada. Se a transcrição falhar, as mensagens chegam do mesmo jeito, com um aviso no lugar do texto, como `[transcrição falhou, tente de novo]` ou `[transcrição em andamento, consulte de novo]`.

> **Pense antes de ligar.** O áudio sai do seu servidor: vai para a [OpenRouter](https://openrouter.ai), que o repassa a um provedor do modelo `openai/whisper-large-v3`. O pedido exige provedores que não guardam os dados (`zdr`), mas a garantia é deles, não deste projeto. Isso inclui a voz de **outras pessoas**. O serviço é pago: cerca de US$ 0,03 a US$ 0,09 por hora de áudio, conforme o provedor.

1. Crie uma chave em [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) e **defina um limite de crédito nela**: é ele que segura o gasto se algo sair do controle.
2. Em `deploy/`, rode o comando uma vez para criar o arquivo e preencha `OPENROUTER_API_KEY` em `transcritor.env`:

   ```bash
   ./mcp-wa.sh transcricao ligar     # cria transcritor.env e para
   ```

3. Rode de novo para ligar, e confira:

   ```bash
   ./mcp-wa.sh transcricao ligar
   ./mcp-wa.sh verificar             # avisa que a transcrição está ligada
   ```

   A imagem do transcritor é construída no servidor (alguns minutos na primeira vez). O OpenWA reinicia, e o WhatsApp reconecta sozinho em cerca de um minuto.

Para desligar: `./mcp-wa.sh transcricao desligar`. Para saber como está: `./mcp-wa.sh transcricao estado`.

**Como funciona.** Um serviço a mais, o `transcritor`, entra entre o `auth` e o `openwa`. Ele repassa tudo sem mexer e, nas três ferramentas de leitura de mensagens, baixa do OpenWA o áudio ou vídeo, converte com `ffmpeg` em memória, envia à OpenRouter e guarda só o texto, para não pagar duas vezes pela mesma mensagem. A busca (`MessageSearch`) também procura nesses textos e devolve o trecho em volta do termo. Cada resposta leva no máximo 80 mil caracteres de transcrição: o que passar sai marcado como cortado ou omitido, e basta ler menos mensagens por vez.

**O que passa a ficar guardado.** Para o transcritor conseguir baixar um áudio, o download de mídia do OpenWA precisa estar ligado. Um plugin (`deploy/plugins/descarta-midia`) tira a mídia de toda mensagem antes de ela ser gravada, de modo que fotos, documentos, áudios e vídeos continuam fora do disco na chegada. Ficam guardados: o texto das transcrições, no volume `transcritor-data`, e o arquivo de cada áudio ou vídeo que foi transcrito, no banco do OpenWA. O comando `transcricao ligar` ativa o plugin **antes** de ligar o download, e o `verificar` acusa falha se o plugin não estiver ativo. Não ligue `MEDIA_DOWNLOAD_ENABLED` à mão. Os status (stories) dos contatos seguem outro caminho, que o plugin não alcança: por isso o `transcricao.yml` põe um teto de 1 byte na mídia deles (`STATUS_MEDIA_MAX_BYTES`), e nenhuma foto ou vídeo de status é guardado.

Variáveis de `deploy/transcritor.env`. Aplique com `docker compose up -d transcritor`:

| Variável | Padrão | Para quê |
|----------|--------|----------|
| `OPENROUTER_API_KEY` | (obrigatória) | Chave da OpenRouter. Você preenche |
| `OPENWA_API_KEY` | (criada pelo comando) | Chave própria do transcritor no OpenWA, limitada à sua sessão |
| `TRANSCRICAO_MODO` | `leitura` | `leitura`: transcreve quando o Claude lê a conversa. `chegada`: transcreve assim que a mensagem chega, e também na leitura. `desligado`: só repassa |
| `TRANSCRICAO_PROVEDOR` | `deepinfra,together` | Provedores aceitos, em ordem de preferência. Precisam estar liberados em [openrouter.ai/settings/privacy](https://openrouter.ai/settings/privacy) |
| `TRANSCRICAO_MODELO` | `openai/whisper-large-v3` | Modelo de transcrição |
| `TRANSCRICAO_IDIOMA` | `pt` | Idioma falado. Vazio deixa o modelo detectar |
| `TRANSCRICAO_MAX_MINUTOS` | `60` | Acima disso, a mídia não é transcrita |
| `TRANSCRICAO_TEMPO_RESPOSTA_S` | `40` | Quanto a leitura espera. O que não terminar sai como "em andamento" e fica pronto para a próxima leitura |

No modo `leitura`, ler uma conversa com muitos áudios transcreve todos eles. Uma mensagem apagada para todos tem a transcrição apagada quando a conversa é lida de novo (ou na hora, no modo `chegada`).

## Comandos do mcp-wa.sh

Rode dentro da pasta `deploy/`, no servidor.

| Comando | O que faz |
|---------|-----------|
| `./mcp-wa.sh configurar vps ENDEREÇO` | Cria a configuração, os segredos e a senha. Use `tunel` no lugar de `vps` para o Cloudflare Tunnel |
| `./mcp-wa.sh parear` | Mostra o QR Code, conecta o WhatsApp e sobe os serviços |
| `./mcp-wa.sh login abrir [segundos]` | Abre a página de senha, por 600 segundos se nada for informado (máximo: 3600) |
| `./mcp-wa.sh login fechar` | Fecha a página na hora |
| `./mcp-wa.sh login estado` | Diz se a página está aberta ou fechada |
| `./mcp-wa.sh verificar` | Confere serviços, sessão, HTTPS e bloqueios |
| `./mcp-wa.sh revogar` | Derruba todos os acessos e cria senha e chave novas (a chave do transcritor também é trocada, ou apagada se a transcrição estiver desligada) |
| `./mcp-wa.sh transcricao ligar` | Liga a [transcrição de áudio e vídeo](#transcrição-de-áudio-e-vídeo). `desligar` e `estado` completam o comando |

## Configuração

O comando `configurar` cria os arquivos abaixo em `deploy/`. Todos estão no `.gitignore`: **não os publique nem os envie a ninguém**.

| Arquivo | Conteúdo |
|---------|----------|
| `.env` | Modalidade, endereço público, `API_KEY_PEPPER` e `API_MASTER_KEY`. Modelo comentado em [`exemplo.env`](deploy/exemplo.env) |
| `auth.env` | Hash da senha do conector e chave interna do OpenWA |
| `tunel.env` | Token do Cloudflare Tunnel, só nessa modalidade |
| `senha-do-conector.txt` | Senha do conector. Apague depois de guardá-la |
| `transcritor.env` | Chave da OpenRouter e chave do transcritor no OpenWA, só com a [transcrição](#transcrição-de-áudio-e-vídeo) ligada |

Variáveis opcionais do `.env`:

| Variável | Padrão | Para quê |
|----------|--------|----------|
| `PERMITIR_ESCRITA` | `false` | `true` publica as [ferramentas de escrita](#ligar-a-escrita) |
| `TZ` | `America/Sao_Paulo` | Fuso horário |
| `IPS_CLAUDE` | `160.79.104.0/21 153.61.216.0/21` | IPs aceitos no MCP. Ajuste se a [lista da Anthropic](https://platform.claude.com/docs/en/api/ip-addresses) mudar |

## Segurança

| Risco | Proteção |
|-------|----------|
| O modelo enviar ou apagar algo | `PERMITIR_ESCRITA=false`, o padrão: as ferramentas de escrita não são publicadas |
| Alguém usar o conector sem permissão | OAuth 2.1 com PKCE e senha aleatória de 128 bits, guardada só como hash bcrypt |
| Tentativas em massa de adivinhar a senha | A página fica fechada e só abre por alguns minutos |
| Varredura da internet | IPs da Anthropic, lista fechada de caminhos e `404` para o resto |
| Roubo do código de autorização | Retorno aceito só para `https://claude.ai/api/mcp/auth_callback` |
| Acesso ao painel e à API do OpenWA | Nenhuma porta publicada por padrão; quando ligado, só em `127.0.0.1`, por túnel SSH |
| Falha explorada num contêiner | Sistema de arquivos somente leitura, sem privilégios extras e redes separadas |
| Imagem adulterada numa atualização | Imagens fixadas por digest |

O que essas medidas **não** cobrem, o que fazer em caso de incidente e como relatar uma falha estão em [SECURITY.md](SECURITY.md).

## Privacidade

- **O que fica no servidor:** a sessão do WhatsApp e as mensagens de texto, sem criptografia própria, no volume `mcp-wa_openwa-data`. Quem tiver acesso de administrador ao servidor, ou ao backup dele, consegue ler tudo.
- **O que não fica:** fotos, áudios, vídeos e documentos recebidos. O download de mídia vem desligado.
- **Com a transcrição ligada** (opcional): o áudio das conversas lidas vai para a OpenRouter e para o provedor do modelo, e ficam no servidor o texto das transcrições e os áudios e vídeos transcritos. Veja [Transcrição de áudio e vídeo](#transcrição-de-áudio-e-vídeo).
- **O que sai do servidor:** só o resultado das consultas que o Claude fizer, que vai para a Anthropic e segue as regras de privacidade da sua conta.
- **Mensagens de terceiros:** suas conversas trazem dados de outras pessoas. Numa empresa ou órgão público, avalie a LGPD e as normas internas antes de conectar um número de trabalho.
- **Este projeto** não coleta nada: não há telemetria nem servidor central.

Para apagar tudo: `docker compose down -v` em `deploy/` e, no celular, **Aparelhos conectados** → remova o aparelho.

## Testes

```bash
tests/testar.sh
```

O teste sobe uma instância descartável em `https://mcp.localhost`, sem WhatsApp, e a apaga no fim. Ele confere os bloqueios, IPs forjados, a página de senha, o fluxo OAuth completo, a revogação, a variável `PERMITIR_ESCRITA` e o liga e desliga da transcrição. Rode numa máquina que não tenha o conector instalado.

O transcritor tem testes próprios, que não precisam de Docker, só de Python 3.13 e `ffmpeg`:

```bash
cd transcritor && pip install -r requirements-dev.txt && pytest
```

## Para agentes de IA

O arquivo [AGENTS.md](AGENTS.md) reúne o mapa do repositório, as regras que não podem ser quebradas e o roteiro para instalar, diagnosticar e alterar o projeto. O Claude Code o carrega por meio do [CLAUDE.md](CLAUDE.md).

## Links

- [OpenWA](https://github.com/rmyndharis/OpenWA) e a [documentação do MCP dele](https://github.com/rmyndharis/OpenWA/blob/main/docs/24-mcp-integration.md)
- [mcp-auth-proxy](https://github.com/sigbit/mcp-auth-proxy)
- [IPs da Anthropic](https://platform.claude.com/docs/en/api/ip-addresses)
- [Hostinger](https://www.hostinger.com/br?REFERRALCODE=KTDFALECOTW5) para hospedar a sua instância (link de indicação)

## Licença

[MIT](LICENSE). O OpenWA e as demais peças têm licenças próprias. Projeto independente, sem vínculo com WhatsApp, Meta ou Anthropic.
