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
| Filtro | IPs da Anthropic em `/mcp`, `/.idp/token`, `/.idp/register` (este, só com a página aberta) e metadados | `deploy/caddy/regras.caddy` |
| Filtro | Telas de login só com o sinal `/config/login-aberto`, que vive em memória | `deploy/caddy/regras.caddy` |
| Filtro | Início do login só com retorno para o Claude | `deploy/caddy/regras.caddy` |
| Auth | OAuth 2.1 com PKCE. Token de acesso de 24 horas e renovação de 30 dias, com rotação | `deploy/docker-compose.yml` |
| OpenWA | Somente leitura; chave limitada a uma sessão | `deploy/lib/openwa.cjs` |
| Rede | `interna` e `borda` sem saída para a internet; painel só em `127.0.0.1` | `deploy/docker-compose.yml` |

## Limites conhecidos

- **Instruções escondidas em mensagens.** Qualquer pessoa pode lhe mandar um texto feito para enganar o modelo. Este servidor não tem ferramentas de escrita, mas o Claude pode ter **outros** conectores com esse poder. Desconfie se ele propuser uma ação que você não pediu e mantenha a confirmação manual das ferramentas que escrevem.
- **Os IPs da Anthropic são compartilhados** por todos os clientes dela. O filtro reduz a exposição, mas quem autentica é o token.
- **O endereço não é segredo.** Na VPS, o certificado HTTPS registra o nome em listas públicas (Certificate Transparency). Evite nomes que entreguem o conteúdo, como `whatsapp.seudominio.com.br`. A proteção não depende disso.
- **Os dados não são criptografados pelo projeto.** O administrador do servidor e o provedor têm acesso técnico ao disco. Trate backups como dado sensível.
- **A chave administrativa do OpenWA** fica no volume `openwa-data`. O filtro impede o uso dela pela internet, mas quem tem acesso ao servidor pode usá-la.
- **Fechar a página de senha não derruba quem já está conectado.** Para isso, use `revogar`.

## Suspeita de acesso indevido

1. **Derrube os acessos ao conector:** `./mcp-wa.sh revogar`. Os tokens emitidos deixam de valer, e a senha e a chave são trocadas.
2. **Se o servidor pode ter sido invadido,** desligue também a sessão: no celular, **Aparelhos conectados** → remova o aparelho. Só trocar a senha não basta, porque a sessão pode ter sido copiada.
3. Consulte os acessos: `docker compose logs filtro`.
4. Reinstale num servidor limpo antes de parear de novo.
