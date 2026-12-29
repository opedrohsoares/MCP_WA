# Como instalar numa VPS da Hostinger

Este guia mostra, passo a passo, como colocar o **MCP_WA** no ar num servidor (VPS) da **[Hostinger](https://www.hostinger.com/br?REFERRALCODE=KTDFALECOTW5)**. No fim, você terá um endereço como `https://mcp.seudominio.com.br/mcp` para cadastrar como conector no Claude e consultar o seu WhatsApp. O conector nasce somente leitura; [ligar a escrita](../../README.md#ligar-a-escrita) é opcional.

Não é preciso saber programar. Você vai copiar e colar alguns comandos num terminal, e o guia explica o que cada um faz. Se preferir, a seção [Instalar com a ajuda de uma IA](#instalar-com-a-ajuda-de-uma-ia) tem um prompt pronto para a sua IA conduzir a instalação com você.

> Os links da Hostinger neste guia são de indicação. O passo a passo serve para qualquer VPS Linux com Docker e as portas 80 e 443 livres.

> **Antes de começar,** leia os avisos do [README principal](../../README.md): o OpenWA não é oficial, e há risco de bloqueio do número.

## Sumário

- [O que você vai precisar](#o-que-você-vai-precisar)
- [O que será montado](#o-que-será-montado)
- [Passo 1: contratar a VPS](#passo-1-contratar-a-vps)
- [Passo 2: abrir o terminal](#passo-2-abrir-o-terminal)
- [Passo 3: escolher o endereço](#passo-3-escolher-o-endereço)
- [Passo 4: liberar as portas](#passo-4-liberar-as-portas)
- [Passo 5: conferir o Docker](#passo-5-conferir-o-docker)
- [Passo 6: baixar o projeto](#passo-6-baixar-o-projeto)
- [Passo 7: configurar](#passo-7-configurar)
- [Passo 8: conectar o WhatsApp](#passo-8-conectar-o-whatsapp)
- [Passo 9: conferir](#passo-9-conferir)
- [Passo 10: conectar no Claude](#passo-10-conectar-no-claude)
- [Instalar com a ajuda de uma IA](#instalar-com-a-ajuda-de-uma-ia)
- [Comandos do dia a dia](#comandos-do-dia-a-dia)
- [Abrir o painel do OpenWA](#abrir-o-painel-do-openwa)
- [Atualizar](#atualizar)
- [Backup e mudança de servidor](#backup-e-mudança-de-servidor)
- [Problemas comuns](#problemas-comuns)
- [Segurança da VPS](#segurança-da-vps)
- [Desinstalar](#desinstalar)

## O que você vai precisar

| Item | Para quê |
|------|----------|
| Uma conta na [Hostinger](https://www.hostinger.com/br?REFERRALCODE=KTDFALECOTW5) e um plano de **VPS** | O computador na nuvem onde o conector vai rodar |
| Um domínio ou subdomínio, **opcional** | Ex.: `mcp.seudominio.com.br`. Sem domínio, dá para usar um endereço gratuito baseado no IP (Passo 3) |
| O celular com o WhatsApp | Para ler o QR Code |
| Uma conta no Claude que aceite conectores personalizados | Para usar o conector |

**Qual plano escolher?** Com uma conta de WhatsApp, o conjunto usa perto de 1,2 GB de RAM, e o limite configurado para o OpenWA é de 3 GB. Uma VPS com **4 GB de RAM** (como o **KVM 1**) atende. Prefira **8 GB** (como o **KVM 2**) se você tem muitas conversas e grupos ou pretende rodar outros sistemas na mesma VPS. Confira os recursos de cada plano na página da Hostinger, porque eles podem mudar.

## O que será montado

```
 Claude                       VPS Hostinger (Docker)
┌──────────┐ HTTPS ┌──────────────────────────────────────────┐      ┌──────────┐
│ conector │ ────> │ filtro ──────> auth ────────> openwa     │ ───> │ WhatsApp │
└──────────┘       │ (Caddy)   (OAuth + senha)      (MCP)     │      └──────────┘
                   └──────────────────────────────────────────┘
```

- **filtro:** a porta de entrada. Emite e renova sozinho o certificado HTTPS e bloqueia tudo o que não for o Claude.
- **auth:** a tela de senha e os tokens de acesso.
- **openwa:** a sessão do WhatsApp e as ferramentas de consulta.

---

## Passo 1: contratar a VPS

1. Acesse **[hostinger.com/br](https://www.hostinger.com/br?REFERRALCODE=KTDFALECOTW5)** e abra o menu **VPS**.
2. Escolha o plano e o período.
3. Conclua o pagamento e entre no **hPanel**, o painel da Hostinger.
4. No assistente de configuração da VPS, preencha:
   - **Localização do servidor:** escolha **Brasil**, se disponível. A sessão do WhatsApp passa a sair do mesmo país em que você está.
   - **Sistema operacional:** procure, entre os aplicativos, a opção **Docker** (um Ubuntu com o Docker já instalado). Se não encontrar, escolha **Ubuntu 24.04**; o Passo 5 instala o Docker.
   - **Senha do root:** crie uma senha forte e **guarde num gerenciador de senhas**. É a senha de administrador do servidor.
   - **Chave SSH:** opcional, mas recomendada para quem já usa.
   - Ofertas adicionais não são necessárias.
5. Aguarde até a VPS aparecer como **em execução**.
6. Anote o **endereço IP** da VPS. Neste guia, o exemplo é `203.0.113.10`.

> **Já tem uma VPS com outros sistemas?** Confira se as portas 80 e 443 estão livres: `ss -ltnp | grep -E ':(80|443) '` não deve mostrar nada. Se já houver um site nelas, use outra VPS ou a modalidade [Cloudflare Tunnel](../tunel/README.md), que não ocupa portas.

## Passo 2: abrir o terminal

**Jeito mais fácil, pelo navegador:** na tela da VPS no hPanel, clique em **Terminal do navegador** (ou "Browser terminal"). Abre uma janela já conectada como `root`.

**Pelo seu computador (SSH):** abra o Terminal (macOS e Linux) ou o PowerShell (Windows) e digite, com o IP da sua VPS:

```bash
ssh root@203.0.113.10
```

Na primeira vez ele pergunta se você confia no servidor: digite `yes` e Enter. Depois, digite a senha do root. Nada aparece enquanto você digita; é normal.

> **Dica:** no terminal do navegador, cole com o botão direito ou `Ctrl+Shift+V`. Cole **um bloco por vez** e espere terminar.

## Passo 3: escolher o endereço

O Claude só aceita conectores com HTTPS, e o certificado precisa de um nome.

### Opção A: domínio próprio (recomendada)

Crie um registro DNS do tipo **A** apontando para o IP da VPS:

| Tipo | Nome | Aponta para | TTL |
|------|------|-------------|-----|
| A | `mcp` | `203.0.113.10` (o IP da sua VPS) | 300 ou o padrão |

- **Domínio na Hostinger:** hPanel → **Domínios** → escolha o domínio → **DNS / Nameservers** → adicione o registro.
- **Domínio em outro lugar:** crie o mesmo registro no painel de DNS de lá. Na Cloudflare, deixe a nuvem **cinza** ("DNS only"). Com a nuvem laranja, o filtro veria o IP da Cloudflare, e não o do Claude, e recusaria tudo.
- **Não crie registro AAAA (IPv6).** O filtro reconhece o Claude pelo IPv4.

Escolha um nome neutro, como `mcp` ou um código aleatório. O nome aparece em registros públicos de certificados: algo como `whatsapp.seudominio.com.br` chama atenção à toa.

A propagação leva de alguns minutos a uma hora. Para conferir, no terminal da VPS:

```bash
getent ahostsv4 mcp.seudominio.com.br
```

Se aparecer o IP da VPS, está pronto.

### Opção B: sem domínio

O serviço gratuito [sslip.io](https://sslip.io) transforma o IP num nome. Troque os pontos por traços e acrescente `.sslip.io`:

```
IP 203.0.113.10   →   endereço 203-0-113-10.sslip.io
```

Não é preciso configurar nada, mas você passa a depender de um serviço de terceiros.

> **Use só para testar.** Quem controla o `sslip.io` decide para onde esse nome aponta: poderia desviá-lo para outro servidor, obter um certificado válido e receber os tokens que o Claude envia. Para uso permanente com a sua conta do WhatsApp, use um domínio seu (Opção A).

## Passo 4: liberar as portas

Se você criou um firewall no hPanel (VPS → **Segurança** → **Firewall**), libere as portas TCP **22**, **80** e **443**. Se não criou, elas já estão abertas.

**Não libere a porta 2785.** Ela é do painel administrativo, fica desligada por padrão e só deve ser acessada pelo próprio servidor.

## Passo 5: conferir o Docker

```bash
docker --version && docker compose version
```

- Se aparecerem duas linhas com números de versão, siga para o Passo 6.
- Se aparecer `command not found`, instale com o script oficial do Docker e repita o comando acima:

```bash
curl -fsSL https://get.docker.com | sh
```

## Passo 6: baixar o projeto

```bash
apt-get update && apt-get install -y git curl openssl
git clone https://github.com/opedrohsoares/MCP_WA.git /opt/mcp-wa
cd /opt/mcp-wa/deploy
```

O que isso faz: instala os programas de apoio, baixa o projeto para `/opt/mcp-wa` e entra na pasta de instalação.

## Passo 7: configurar

Troque `mcp.seudominio.com.br` pelo endereço do Passo 3, sem `https://`:

```bash
./mcp-wa.sh configurar vps mcp.seudominio.com.br
```

O comando cria os segredos do servidor e a **senha do conector**, que você vai digitar no Passo 10. Nenhum deles aparece na tela. A senha fica em `/opt/mcp-wa/deploy/senha-do-conector.txt`.

## Passo 8: conectar o WhatsApp

```bash
./mcp-wa.sh parear
```

Na primeira vez, ele baixa cerca de 3 GB de imagens, o que leva alguns minutos. Depois aparece um **QR Code** no terminal:

1. No celular, abra o WhatsApp → **Aparelhos conectados** → **Conectar um aparelho**.
2. Aponte a câmera para o QR Code.
3. O código muda a cada poucos segundos. Use sempre o último que aparecer.

Quando surgir `WhatsApp conectado.`, o comando sobe os outros serviços e termina com `Tudo no ar.`

> **O QR Code apareceu cortado ou deformado?** Aumente a janela ou diminua a letra do terminal: ele precisa de 70 colunas e 35 linhas. Se não resolver, use o [painel](#abrir-o-painel-do-openwa).

## Passo 9: conferir

```bash
./mcp-wa.sh verificar
```

Todas as linhas devem começar com `OK`, e a última deve ser `Tudo certo.` Logo após subir, o certificado HTTPS pode levar um ou dois minutos: se as linhas com `https://` falharem, espere e rode de novo.

> **Abri o endereço no navegador e deu página em branco ou erro 404.** É o esperado. O servidor não se apresenta a estranhos, e o seu navegador é um deles.

## Passo 10: conectar no Claude

1. Veja a senha do conector e copie-a para o seu gerenciador de senhas:

   ```bash
   cat senha-do-conector.txt
   ```

2. Abra a página de senha. Ela fecha sozinha em 10 minutos:

   ```bash
   ./mcp-wa.sh login abrir
   ```

3. Acesse [claude.ai](https://claude.ai) → **Configurações** → **Conectores** → **Adicionar conector personalizado**.
4. Dê um nome, como `WhatsApp`, e cole o endereço **terminando em `/mcp`**: `https://mcp.seudominio.com.br/mcp`
5. Clique em **Conectar**, digite a senha e autorize.
6. Faça um teste no Claude: *"Liste minhas conversas mais recentes do WhatsApp"*.
7. Feche a página e apague o arquivo da senha:

   ```bash
   ./mcp-wa.sh login fechar
   rm senha-do-conector.txt
   ```

O conector passa a valer no Claude web, no computador e no celular. O acesso se renova sozinho, com a página fechada.

---

## Instalar com a ajuda de uma IA

Uma IA com acesso a terminal (Claude Code, Cursor, Codex etc.) pode executar os comandos com você. Numa IA de conversa comum, ela guia passo a passo, e você cola os comandos no terminal da VPS.

**Como usar:** copie o bloco abaixo, preencha os campos entre colchetes e cole na sua IA.

```text
Quero instalar o MCP_WA (WhatsApp como conector somente leitura do Claude) numa VPS da Hostinger e preciso que você me conduza, um passo por vez.

MEUS DADOS
- IP da VPS: [COLE AQUI O IP, ex.: 203.0.113.10]
- Endereço público: [ex.: mcp.seudominio.com.br. Sem domínio, o IP com traços + .sslip.io, ex.: 203-0-113-10.sslip.io]

COMO VOCÊ DEVE TRABALHAR
- Siga o guia oficial: https://github.com/opedrohsoares/MCP_WA/blob/main/deploy/vps/README.md e as regras de https://github.com/opedrohsoares/MCP_WA/blob/main/AGENTS.md . Se puder abrir links, leia os dois antes de começar. Não invente passos fora deles.
- Um passo por vez: explique em uma ou duas frases o que o comando faz, mostre o comando já com os meus dados e espere o resultado antes de seguir.
- Se você consegue executar comandos, rode-os você mesmo, mas me mostre cada um antes. O acesso à VPS é "ssh root@IP".
- Nunca peça, leia ou mostre a senha do root, a senha do conector ou o conteúdo de .env, auth.env e senha-do-conector.txt. Quando eu precisar da senha do conector, diga onde está o arquivo e eu abro no meu terminal.
- Mantenha PERMITIR_ESCRITA=false. Só mude se eu pedir, depois de me explicar o risco.
- Não libere a porta 2785, não desative o firewall, não altere o SSH e não apague volumes do Docker sem me perguntar.
- Se um comando falhar, leia a mensagem, consulte "Problemas comuns" no guia e me diga o que viu antes de propor a correção.

ROTEIRO (na VPS, como root)
1. DNS: "getent ahostsv4 <ENDEREÇO>" precisa devolver o IP da VPS. Se não bater, me ajude a criar o registro A, sem AAAA e sem proxy da Cloudflare.
2. Portas: 80 e 443 livres ("ss -ltnp | grep -E ':(80|443) '" vazio) e liberadas no firewall do hPanel, se houver um.
3. Docker: "docker --version && docker compose version". Se não existir: "curl -fsSL https://get.docker.com | sh".
4. Baixar:
   apt-get update && apt-get install -y git curl openssl
   git clone https://github.com/opedrohsoares/MCP_WA.git /opt/mcp-wa
   cd /opt/mcp-wa/deploy
5. Configurar: ./mcp-wa.sh configurar vps <ENDEREÇO>
6. Parear: ./mcp-wa.sh parear . O comando mostra um QR Code e espera eu ler com o celular. Se eu não conseguir ver a saída enquanto você executa, peça que eu rode esse comando no meu terminal.
7. Conferir: ./mcp-wa.sh verificar . Precisa terminar com "Tudo certo.". Se só as linhas com https:// falharem, espere dois minutos e repita; depois veja "docker compose logs filtro --tail 50".
8. Conectar no Claude: rode "./mcp-wa.sh login abrir" e me explique como adicionar o conector (Configurações → Conectores → Adicionar conector personalizado, endereço https://<ENDEREÇO>/mcp). Quem digita a senha sou eu.
9. Depois que eu confirmar que funcionou: "./mcp-wa.sh login fechar" e me lembre de guardar a senha e apagar senha-do-conector.txt.

Comece pelo passo 1.
```

---

## Comandos do dia a dia

Todos rodam dentro de `/opt/mcp-wa/deploy`.

| Para quê | Comando |
|----------|---------|
| Conferir se está tudo certo | `./mcp-wa.sh verificar` |
| Ver os serviços | `docker compose ps` |
| Ligar ou desligar a escrita | Edite `PERMITIR_ESCRITA` no `.env` e rode `docker compose up -d` ([detalhes](../../README.md#ligar-a-escrita)) |
| Ligar ou desligar a transcrição de áudio e vídeo | `./mcp-wa.sh transcricao ligar` ou `desligar` ([detalhes](../../README.md#transcrição-de-áudio-e-vídeo)) |
| Conectar o Claude de novo | `./mcp-wa.sh login abrir` |
| Conectar o WhatsApp de novo | `./mcp-wa.sh parear` |
| Derrubar todos os acessos ao conector | `./mcp-wa.sh revogar` |
| Ver os acessos | `docker compose logs filtro --tail 50` |
| Ver o log do WhatsApp | `docker compose logs openwa --tail 50` |
| Reiniciar | `docker compose restart` |
| Parar | `docker compose down` |
| Subir de novo | `docker compose up -d` |
| Uso de memória e CPU | `docker stats --no-stream` |

Se a VPS reiniciar, os serviços voltam sozinhos, e o WhatsApp reconecta sem novo QR Code.

> **Cuidado:** `docker compose down` só para os serviços. Com `-v` no fim, ele **apaga** a sessão e as mensagens.

## Abrir o painel do OpenWA

O painel não é necessário no dia a dia e vem desligado: nenhuma porta dele é publicada. Para usá-lo, ligue-o **na VPS**, na pasta `deploy`:

```bash
sed -i 's/^COMPOSE_FILE=.*/&:painel.yml/' .env
docker compose up -d openwa
```

No macOS, o `sed -i` é diferente: acrescente `:painel.yml` ao fim da linha `COMPOSE_FILE` do `.env` à mão. O painel passa a responder só em `127.0.0.1:2785`, dentro do servidor. Crie um túnel SSH **no seu computador** e deixe a janela aberta:

```bash
ssh -N -L 2785:127.0.0.1:2785 root@203.0.113.10
```

Abra `http://localhost:2785` no navegador. O painel pede uma chave de API. A administrativa é mostrada por este comando, **na VPS**:

```bash
docker compose exec openwa cat /app/data/.api-key; echo
```

Essa chave controla tudo, inclusive o envio de mensagens. Não a compartilhe nem a cole numa IA.

Quando terminar, desligue o painel:

```bash
sed -i 's/:painel\.yml//' .env
docker compose up -d openwa
```

O `./mcp-wa.sh verificar` avisa enquanto ele estiver ligado.

## Atualizar

```bash
cd /opt/mcp-wa && git pull
cd deploy && docker compose pull --ignore-buildable && docker compose up -d --build && docker compose restart filtro
./mcp-wa.sh verificar
docker image prune -f
```

As imagens têm versão fixa: elas só mudam quando o repositório muda. A sessão, a senha e o acesso do Claude são mantidos. Faça um [backup](#backup-e-mudança-de-servidor) antes.

## Backup e mudança de servidor

O backup contém a sessão do WhatsApp e as suas mensagens. **Quem o tiver pode agir como você no WhatsApp.** Guarde-o em local criptografado.

```bash
cd /opt/mcp-wa/deploy
docker compose stop
docker run --rm -v mcp-wa_openwa-data:/openwa:ro -v mcp-wa_auth-data:/auth:ro -v "$PWD":/copia \
  alpine sh -c 'umask 077 && tar czf /copia/backup.tar.gz -C / openwa auth'
docker compose start
```

Guarde também `.env` e `auth.env`: sem o `API_KEY_PEPPER` original, as chaves do backup não funcionam. Com a transcrição ligada, guarde ainda o `transcritor.env`. As transcrições já feitas (volume `transcritor-data`) não entram neste backup: no servidor novo, elas são refeitas quando as conversas forem lidas.

Para restaurar noutra VPS, **desligue antes a antiga** (`docker compose down`). Duas cópias da mesma sessão ligadas ao mesmo tempo podem corromper a conexão. Na VPS nova, siga os Passos 1 a 6, copie `.env`, `auth.env` e `backup.tar.gz` para `/opt/mcp-wa/deploy` e rode:

```bash
docker compose create
docker run --rm -v mcp-wa_openwa-data:/openwa -v mcp-wa_auth-data:/auth -v "$PWD":/copia:ro \
  alpine tar xzf /copia/backup.tar.gz -C /
docker compose up -d
```

Aponte o DNS para o IP novo e apague o arquivo de backup.

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---------|----------------|-------------|
| `verificar` falha nas linhas `https://`, com `obtido '000'` | Certificado ainda não emitido, DNS errado ou portas fechadas | Espere dois minutos. Confira `getent ahostsv4 SEU_ENDEREÇO`, as portas 80 e 443 e `docker compose logs filtro --tail 50` |
| Log do filtro fala em `rate limit` ou `too many certificates` | Limite do Let's Encrypt, comum com sslip.io | Espere uma hora e rode `docker compose restart filtro`, ou use um domínio próprio |
| `port is already allocated` ou `address already in use` | Outro programa usa a porta 80 ou 443 | Descubra qual com `ss -ltnp`. Use outra VPS ou o [Cloudflare Tunnel](../tunel/README.md) |
| O Claude diz que não conseguiu conectar | A página de senha está fechada | `./mcp-wa.sh login abrir` e tente de novo dentro do prazo |
| Página de senha aberta e o Claude ainda não conecta | Nuvem laranja da Cloudflare, registro AAAA ou mudança nos IPs da Anthropic | Veja o `client_ip` em `docker compose logs filtro --tail 20` e compare com a [lista oficial](https://platform.claude.com/docs/en/api/ip-addresses). Se ela mudou, ajuste `IPS_CLAUDE` no `.env` e rode `docker compose up -d` |
| Senha recusada | Espaço copiado junto ou senha antiga | Copie de novo, sem espaços. Se a perdeu, rode `./mcp-wa.sh revogar` para criar outra |
| O conector funcionava e pede para reconectar | Mais de 30 dias sem uso, ou acesso revogado | Abra a página de senha e reconecte |
| `verificar` mostra a sessão como `qr_ready` ou `disconnected` | O aparelho foi removido no celular ou a conexão caiu | `./mcp-wa.sh parear` |
| O Claude não encontra mensagens antigas | Só as mensagens recebidas depois da conexão ficam guardadas | Peça o histórico da conversa específica: *"busque o histórico da conversa com a Ana"* |
| `openwa` reinicia ou aparece `Killed` | Falta de memória | Confira com `free -h` e `docker stats --no-stream`. Passe para um plano maior |
| `no space left on device` | Disco cheio | Veja com `df -h` e apague imagens sem uso: `docker image prune -af` |
| `rode ./mcp-wa.sh configurar` ao usar o `docker compose` | Pasta errada ou falta o Passo 7 | Entre em `/opt/mcp-wa/deploy` |

## Segurança da VPS

- **Use chave SSH** no lugar da senha do root, se puder. O hPanel permite cadastrá-la.
- **Ative a verificação em duas etapas** na conta da Hostinger: quem entra no hPanel controla a VPS.
- **Atualize o sistema** de vez em quando: `apt-get update && apt-get upgrade -y`.
- **Não publique a porta 2785 na internet.** O Docker passa por cima do `ufw`, então uma regra de firewall no Ubuntu não a protegeria. Use só o `painel.yml`, que a prende em `127.0.0.1`.
- **Snapshots e backups da Hostinger** também contêm suas mensagens e a sessão do WhatsApp.
- Em caso de suspeita de acesso indevido, siga o [SECURITY.md](../../SECURITY.md#suspeita-de-acesso-indevido).

## Desinstalar

1. No Claude, remova o conector.
2. Na VPS (**apaga** a sessão e as mensagens):

   ```bash
   cd /opt/mcp-wa/deploy && docker compose down -v
   cd / && rm -rf /opt/mcp-wa
   ```

3. No celular, **Aparelhos conectados** → remova o aparelho.
4. Apague o registro DNS e, se não for mais usar a VPS, cancele o plano e os snapshots.
