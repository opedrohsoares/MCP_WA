# Como instalar com Cloudflare Tunnel

Use esta modalidade para rodar o **MCP_WA** num computador que fica ligado 24 horas, em casa ou no escritório, ou numa VPS em que as portas 80 e 443 já estão ocupadas. O túnel faz a conexão de dentro para fora: **não é preciso abrir portas** no roteador nem ter IP fixo.

Se você não tem um computador sempre ligado, siga o guia da [VPS na Hostinger](../vps/README.md).

## O que você vai precisar

| Item | Observação |
|------|------------|
| Computador Linux ou macOS ligado 24 horas | 4 GB de RAM livres para o Docker. No Windows, rode dentro do WSL 2 |
| Docker com Compose v2 | No macOS, Docker Desktop, com a opção de iniciar no login ativada |
| Um domínio na [Cloudflare](https://www.cloudflare.com) | O plano gratuito basta |
| O celular com o WhatsApp | Para ler o QR Code |

O computador não pode entrar em repouso. Se ele criptografa o disco, os serviços só voltam depois que alguém digitar a senha após uma reinicialização.

## Passo 1: baixar e configurar

Escolha um subdomínio de **um nível só**, como `mcp.seudominio.com.br`. O certificado padrão da Cloudflare cobre `*.seudominio.com.br`, mas não `a.b.seudominio.com.br`.

```bash
git clone https://github.com/opedrohsoares/MCP_WA.git ~/mcp-wa
cd ~/mcp-wa/deploy
./mcp-wa.sh configurar tunel mcp.seudominio.com.br
```

> **Quer dificultar a descoberta do endereço?** Use um código aleatório no lugar de `mcp`; `openssl rand -hex 8` gera um. Como o certificado é curinga, o nome não aparece nos registros públicos de certificados. É só um reforço: a proteção vem do filtro e da senha.

## Passo 2: criar o túnel na Cloudflare

1. No [painel da Cloudflare](https://dash.cloudflare.com), abra **Networking** → **Tunnels** e crie um túnel. Dê um nome, como `mcp-wa`.
2. A tela mostra um comando de instalação que contém um **token**, um texto longo que começa com `eyJ`. Não rode o comando: copie só o token.
3. No computador, abra `tunel.env` num editor (ex.: `nano tunel.env`) e cole o token depois do sinal de igual:

   ```
   TUNNEL_TOKEN=eyJ...
   ```

   Quem tem o token pode se passar pelo seu túnel. Não o compartilhe nem o cole numa IA.
4. De volta ao painel, na aba **Routes** do túnel, escolha **Add route** → **Published application** e preencha:
   - **Hostname:** o endereço do Passo 1
   - **Service URL:** `http://filtro:8080`

   O destino precisa ser o `filtro`, que aplica todas as regras de acesso. O túnel fica numa rede em que só o `filtro` existe: outro destino simplesmente não responde.

O registro DNS é criado pela própria Cloudflare. Os nomes dos menus podem mudar; a referência é a [documentação do Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/).

## Passo 3: conectar o WhatsApp e conferir

```bash
./mcp-wa.sh parear
./mcp-wa.sh verificar
```

O `parear` mostra o QR Code: no celular, **Aparelhos conectados** → **Conectar um aparelho**. O `verificar` deve terminar com `Tudo certo.`

## Passo 4: conectar no Claude

Igual à VPS: siga o [Passo 10 do outro guia](../vps/README.md#passo-10-conectar-no-claude).

## Dia a dia

Os [comandos](../vps/README.md#comandos-do-dia-a-dia), a [atualização](../vps/README.md#atualizar) e o [backup](../vps/README.md#backup-e-mudança-de-servidor) são os mesmos da VPS, trocando `/opt/mcp-wa` por `~/mcp-wa`. O [painel](../vps/README.md#abrir-o-painel-do-openwa), quando ligado, abre direto no próprio computador, em `http://localhost:2785`.

## O que muda em relação à VPS

- **A Cloudflare vê o conteúdo.** O HTTPS termina nos servidores dela, e não no seu computador: as mensagens que o Claude lê passam por lá em texto claro. Na VPS, só o seu servidor as vê. Se isso não for aceitável para os seus dados, use a VPS.
- **A conta da Cloudflare faz parte da proteção.** Quem entra nela controla a rota do túnel. Ative a verificação em duas etapas.
- **O WhatsApp sai pela internet do seu computador, fora do túnel.** O túnel só cobre a entrada. Com `PERMITIR_ESCRITA=true`, enviar um link ou uma mídia por URL faz o servidor buscar esse endereço, e quem o hospeda vê o IP da sua rede.

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---------|----------------|-------------|
| `preencha TUNNEL_TOKEN em tunel.env` | O token não foi colado | Refaça o item 3 do Passo 2 |
| O túnel não aparece como ativo na Cloudflare | Token errado ou a rede bloqueia a saída | `docker compose logs tunel --tail 50`. A rede precisa permitir saída pela porta 7844 |
| `verificar` mostra `502` ou `530` nas linhas `https://` | Rota ausente ou com outro endereço | O **Service URL** precisa ser exatamente `http://filtro:8080` |
| `verificar` mostra `403` | Alguma regra da Cloudflare (WAF, Bot Fight Mode, Access) está na frente | Crie uma exceção para este endereço |
| Erro de certificado | Subdomínio de dois níveis | Use um nível só |
| O Claude parou de responder | Computador em repouso ou Docker desligado | Ajuste a energia do computador e o início automático do Docker |

Os demais casos estão nos [problemas comuns da VPS](../vps/README.md#problemas-comuns).
